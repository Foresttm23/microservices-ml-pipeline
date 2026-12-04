from uuid import uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from auth.api.v1.auth import router
from auth.dependencies.service import get_auth_service
from auth.exceptions.auth_errors import (
    AUTH_ERROR_MAP,
    EmailAlreadyRegistered,
    InvalidCredentials,
)
from auth.schemas.user import UserEntity
from shared.core.exceptions import global_exception_handler

PAYLOAD = {"email": "user@example.com", "password": "Password1"}


class FakeAuthService:
    def __init__(self, error: Exception | None = None) -> None:
        self.error = error

    async def register_user(self, email: str, password: str) -> UserEntity:
        if self.error:
            raise self.error
        return UserEntity(id=uuid4(), email=email, hashed_password="hash")

    async def authenticate_user(self, email: str, password: str) -> UserEntity:
        raise self.error or InvalidCredentials()


def make_client(service: FakeAuthService) -> TestClient:
    app = FastAPI()
    app.include_router(router)
    global_exception_handler(app, service_error_map=AUTH_ERROR_MAP)
    app.dependency_overrides[get_auth_service] = lambda: service
    return TestClient(app)


def test_register_returns_201_with_user():
    response = make_client(FakeAuthService()).post("/auth/register", json=PAYLOAD)

    assert response.status_code == 201
    assert response.json()["email"] == PAYLOAD["email"]
    assert "hashed_password" not in response.json()


def test_register_existing_email_returns_409_conflict():
    client = make_client(FakeAuthService(EmailAlreadyRegistered()))

    response = client.post("/auth/register", json=PAYLOAD)

    assert response.status_code == 409
    assert response.json() == {"detail": "An account with this email already exists."}


def test_login_with_wrong_password_returns_401():
    response = make_client(FakeAuthService()).post("/auth/login", json=PAYLOAD)

    assert response.status_code == 401


@pytest.mark.parametrize("password", ["short1A", "password1", "PASSWORD1", "Password"])
def test_register_rejects_weak_password_with_422(password):
    client = make_client(FakeAuthService())

    response = client.post("/auth/register", json={**PAYLOAD, "password": password})

    assert response.status_code == 422
