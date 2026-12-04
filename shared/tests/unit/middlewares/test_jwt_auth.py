from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta

import jwt
import pytest
from fastapi import FastAPI, Request
from fastapi.testclient import TestClient

from shared.middlewares import JWTAuthMiddleware, decode_jwt_token
from shared.middlewares.auth import is_public_path


@dataclass
class JWTSettings:
    JWT_ENABLED: bool = True
    JWT_SECRET_KEY: str = "unit-test-secret-key-0123456789abcdef"
    JWT_ALGORITHM: str = "HS256"
    JWT_ISSUER: str | None = "test-issuer"
    JWT_AUDIENCE: str | None = "test-audience"
    JWT_USER_ID_CLAIM: str = "sub"
    JWT_LEEWAY_SECONDS: int = 0
    JWT_PUBLIC_PATHS: list[str] = field(default_factory=lambda: ["/", "/public"])


SETTINGS = JWTSettings()


def make_token(
    token_type: str | None = "access",
    *,
    expires_in: timedelta = timedelta(minutes=5),
    secret: str = SETTINGS.JWT_SECRET_KEY,
    sub: str = "user-1",
) -> str:
    now = datetime.now(UTC)
    payload: dict[str, object] = {
        "sub": sub,
        "iat": int(now.timestamp()),
        "exp": int((now + expires_in).timestamp()),
        "iss": SETTINGS.JWT_ISSUER,
        "aud": SETTINGS.JWT_AUDIENCE,
    }
    if token_type is not None:
        payload["token_type"] = token_type
    return jwt.encode(payload, secret, algorithm=SETTINGS.JWT_ALGORITHM)


# --- decode_jwt_token ---


def test_decode_accepts_access_token():
    payload = decode_jwt_token(make_token("access"), SETTINGS)
    assert payload["sub"] == "user-1"


def test_decode_rejects_refresh_token():
    with pytest.raises(jwt.InvalidTokenError):
        decode_jwt_token(make_token("refresh"), SETTINGS)


def test_decode_rejects_token_without_type():
    with pytest.raises(jwt.InvalidTokenError):
        decode_jwt_token(make_token(None), SETTINGS)


def test_decode_rejects_expired_token():
    with pytest.raises(jwt.ExpiredSignatureError):
        decode_jwt_token(make_token(expires_in=timedelta(minutes=-1)), SETTINGS)


def test_decode_rejects_wrong_signature():
    with pytest.raises(jwt.InvalidSignatureError):
        decode_jwt_token(make_token(secret="another-unit-test-secret-0123456789ab"), SETTINGS)


# --- JWTAuthMiddleware ---


@pytest.fixture
def client() -> TestClient:
    app = FastAPI()

    @app.get("/private")
    async def private(request: Request):
        return {"user_id": request.state.user_id}

    @app.get("/public")
    async def public(request: Request):
        return {"user_id": request.state.user_id}

    app.add_middleware(JWTAuthMiddleware, settings=SETTINGS)
    return TestClient(app)


def auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def test_middleware_sets_user_id_from_access_token(client):
    response = client.get("/private", headers=auth(make_token("access")))
    assert response.status_code == 200
    assert response.json() == {"user_id": "user-1"}


def test_middleware_rejects_private_path_without_token(client):
    response = client.get("/private")
    assert response.status_code == 401


def test_middleware_rejects_refresh_token(client):
    response = client.get("/private", headers=auth(make_token("refresh")))
    assert response.status_code == 401


def test_middleware_allows_public_path_without_token(client):
    response = client.get("/public")
    assert response.status_code == 200
    assert response.json() == {"user_id": "anonymous"}


def test_root_public_path_does_not_open_other_routes(client):
    """Regression: "/" in JWT_PUBLIC_PATHS used to make every route public."""
    response = client.get("/private")
    assert response.status_code == 401


@pytest.mark.parametrize(
    ("path", "expected"),
    [
        ("/", True),
        ("/docs", True),
        ("/docs/oauth2-redirect", True),
        ("/auth/login", True),
        ("/chats", False),
        ("/auth/me", False),
        ("/docsx", False),
        ("/pipelines/default/run", False),
    ],
)
def test_is_public_path(path, expected):
    public = ["/", "/docs", "/openapi.json", "/auth/login"]
    assert is_public_path(path, public) is expected
