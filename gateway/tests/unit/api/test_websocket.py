from datetime import UTC, datetime, timedelta

import jwt
import pytest
from fastapi import FastAPI, WebSocketDisconnect
from fastapi.testclient import TestClient

from gateway.api.v1 import websocket as ws_module
from gateway.core.config import GatewaySettings

SECRET = "unit-test-secret-key-0123456789abcdef"


def make_settings(**overrides) -> GatewaySettings:
    values = {
        "JWT_ENABLED": True,
        "JWT_SECRET_KEY": SECRET,
        "JWT_ISSUER": None,
        "JWT_AUDIENCE": None,
    }
    values.update(overrides)
    return GatewaySettings(**values)


def make_token(token_type: str, sub: str = "user-1") -> str:
    now = datetime.now(UTC)
    payload = {
        "sub": sub,
        "token_type": token_type,
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(minutes=5)).timestamp()),
    }
    return jwt.encode(payload, SECRET, algorithm="HS256")


class FakePubSub:
    """Replaces RedisPubSub: yields predefined messages for any channel."""

    channels: list[str] = []
    messages: list[bytes] = [b'{"status": "COMPLETED"}']

    def __init__(self, client) -> None:
        pass

    async def listen(self, channel: str):
        FakePubSub.channels.append(channel)
        for message in self.messages:
            yield message


@pytest.fixture
def client(monkeypatch):
    settings = make_settings()
    FakePubSub.channels = []
    monkeypatch.setattr(ws_module, "get_settings", lambda: settings)
    monkeypatch.setattr(ws_module, "RedisPubSub", FakePubSub)
    monkeypatch.setattr(ws_module, "get_redis_client", lambda: None)

    app = FastAPI()
    app.include_router(ws_module.router)
    return TestClient(app)


def assert_closed_with_policy_violation(client: TestClient, url: str) -> None:
    with pytest.raises(WebSocketDisconnect) as exc_info:
        with client.websocket_connect(url) as websocket:
            websocket.receive_text()
    assert exc_info.value.code == 1008


def test_valid_access_token_subscribes_to_user_channel(client):
    with client.websocket_connect(f"/ws/results/?token={make_token('access')}") as websocket:
        assert websocket.receive_text() == '{"status": "COMPLETED"}'
    assert FakePubSub.channels == ["results:user-1"]


def test_missing_token_is_rejected(client):
    assert_closed_with_policy_violation(client, "/ws/results/")
    assert FakePubSub.channels == []


def test_anonymous_token_is_rejected(client):
    assert_closed_with_policy_violation(client, "/ws/results/?token=anonymous")
    assert FakePubSub.channels == []


def test_refresh_token_is_rejected(client):
    assert_closed_with_policy_violation(client, f"/ws/results/?token={make_token('refresh')}")
    assert FakePubSub.channels == []


def test_invalid_signature_is_rejected(client):
    forged = jwt.encode({"sub": "user-2", "token_type": "access"}, "wrong-unit-test-secret-0123456789abcd", algorithm="HS256")
    assert_closed_with_policy_violation(client, f"/ws/results/?token={forged}")
    assert FakePubSub.channels == []
