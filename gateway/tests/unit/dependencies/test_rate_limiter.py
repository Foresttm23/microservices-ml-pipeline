from types import SimpleNamespace

import pytest

from gateway.dependencies.rate_limiter import global_identifier


def make_request(headers: dict[str, str] | None = None, host: str | None = "10.0.0.5"):
    client = SimpleNamespace(host=host) if host else None
    return SimpleNamespace(headers=headers or {}, client=client)


@pytest.mark.asyncio
async def test_identifier_uses_client_ip():
    assert await global_identifier(make_request()) == "global_limit:10.0.0.5"


@pytest.mark.asyncio
async def test_identifier_prefers_first_forwarded_ip():
    request = make_request({"X-Forwarded-For": "203.0.113.7,10.0.0.1"})
    assert await global_identifier(request) == "global_limit:203.0.113.7"


@pytest.mark.asyncio
async def test_identifier_falls_back_to_localhost_without_client():
    assert await global_identifier(make_request(host=None)) == "global_limit:127.0.0.1"
