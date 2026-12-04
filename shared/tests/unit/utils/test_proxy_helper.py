import httpx
import pytest
from fastapi import FastAPI, Request
from fastapi.testclient import TestClient

from shared.core.config import CORRELATION_ID_HEADER, USER_ID_HEADER
from shared.utils import proxy_request


class UpstreamFailed(Exception):
    pass


def make_client(upstream_status: int, captured: dict) -> TestClient:
    def handler(request: httpx.Request) -> httpx.Response:
        captured["url"] = str(request.url)
        captured["headers"] = request.headers
        captured["body"] = request.content
        return httpx.Response(upstream_status, json={"ok": upstream_status < 400})

    upstream = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    app = FastAPI()

    @app.post("/proxy")
    async def proxy(request: Request):
        request.state.correlation_id = "corr-1"
        request.state.user_id = "user-1"
        return await proxy_request(
            request,
            upstream,
            "http://upstream/api/run/default",
            status_error_map={502: UpstreamFailed},
        )

    return TestClient(app, raise_server_exceptions=True)


def test_proxy_forwards_body_query_and_context_headers():
    captured: dict = {}
    client = make_client(202, captured)

    response = client.post("/proxy?skip=5", json={"message": "hi"})

    assert response.status_code == 202
    assert captured["url"] == "http://upstream/api/run/default?skip=5"
    assert captured["headers"][USER_ID_HEADER] == "user-1"
    assert captured["headers"][CORRELATION_ID_HEADER] == "corr-1"
    assert captured["headers"]["host"] == "upstream"  # client host is not forwarded
    assert captured["body"] == b'{"message":"hi"}'


def test_proxy_passes_through_client_errors():
    client = make_client(404, {})
    response = client.post("/proxy", json={})
    assert response.status_code == 404
    assert response.json() == {"ok": False}


def test_proxy_maps_mapped_status_to_exception():
    client = make_client(502, {})
    with pytest.raises(UpstreamFailed):
        client.post("/proxy", json={})
