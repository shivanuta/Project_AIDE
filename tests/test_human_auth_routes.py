
import pytest

from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient

from app.auth.models import initialize_auth_tables
from app.auth.routes import router
from app.auth.dependencies import require_permission
from app.auth.service import create_user


@pytest.fixture
def client(tmp_path, monkeypatch):
    db_path = tmp_path / "test_auth_routes.db"

    monkeypatch.setattr(
        "app.database.DB_PATH",
        db_path,
    )

    initialize_auth_tables()

    create_user(
        username="admin",
        display_name="Test Admin",
        password="TestAdminPassword@123",
        role="admin",
    )

    app = FastAPI()
    app.include_router(router)

    @app.get("/protected")
    def protected(
        user=Depends(require_permission("products.read")),
    ):
        return {"user": user}

    return TestClient(app)


def login(client):
    return client.post(
        "/auth/login",
        json={
            "username": "admin",
            "password": "TestAdminPassword@123",
        },
    )


def test_login_success(client):
    response = login(client)

    assert response.status_code == 200
    assert response.json()["user"]["role"] == "admin"
    assert "csrf_token" in response.json()
    assert "aide_session" in response.cookies


def test_invalid_login(client):
    response = client.post(
        "/auth/login",
        json={
            "username": "admin",
            "password": "WrongPassword@123",
        },
    )

    assert response.status_code == 401


def test_current_user_requires_login(client):
    response = client.get("/auth/me")

    assert response.status_code == 401


def test_current_user_after_login(client):
    login(client)

    response = client.get("/auth/me")

    assert response.status_code == 200
    assert response.json()["user"]["username"] == "admin"


def test_protected_endpoint_requires_login(client):
    response = client.get("/protected")

    assert response.status_code == 401


def test_protected_endpoint_with_login(client):
    login(client)

    response = client.get("/protected")

    assert response.status_code == 200


def test_logout_requires_csrf(client):
    login(client)

    response = client.post("/auth/logout")

    assert response.status_code == 403


def test_logout_with_csrf(client):
    login_response = login(client)
    csrf = login_response.json()["csrf_token"]

    response = client.post(
        "/auth/logout",
        headers={"X-CSRF-Token": csrf},
    )

    assert response.status_code == 200

    me_response = client.get("/auth/me")

    assert me_response.status_code == 401


def test_logout_rejects_invalid_csrf(client):
    login(client)

    response = client.post(
        "/auth/logout",
        headers={"X-CSRF-Token": "invalid-token"},
    )

    assert response.status_code == 403

    me_response = client.get("/auth/me")
    assert me_response.status_code == 200


def test_password_change_requires_csrf(client):
    login(client)

    response = client.post(
        "/auth/change-password",
        json={
            "current_password": "TestAdminPassword@123",
            "new_password": "New-TestAdminPassword@2026!",
        },
    )

    assert response.status_code == 403


def test_password_change_rejects_invalid_csrf(client):
    login(client)

    response = client.post(
        "/auth/change-password",
        headers={"X-CSRF-Token": "invalid-token"},
        json={
            "current_password": "TestAdminPassword@123",
            "new_password": "New-TestAdminPassword@2026!",
        },
    )

    assert response.status_code == 403
def test_session_cookie_security_attributes(client):
    response = login(client)

    assert response.status_code == 200

    cookie = response.headers["set-cookie"].lower()

    assert "httponly" in cookie
    assert "samesite=lax" in cookie
    assert "path=/" in cookie
    assert "max-age=43200" in cookie


def test_session_cookie_secure_flag_when_enabled(client, monkeypatch):
    monkeypatch.setenv("AIDE_COOKIE_SECURE", "true")

    response = login(client)

    assert response.status_code == 200

    cookie = response.headers["set-cookie"].lower()

    assert "secure" in cookie
    assert "httponly" in cookie
    assert "samesite=lax" in cookie
def test_logout_clears_session_cookie_securely(client):
    login_response = login(client)
    csrf = login_response.json()["csrf_token"]

    response = client.post(
        "/auth/logout",
        headers={"X-CSRF-Token": csrf},
    )

    assert response.status_code == 200

    cookie = response.headers["set-cookie"].lower()

    assert "aide_session=" in cookie
    assert "max-age=0" in cookie
    assert "httponly" in cookie
    assert "samesite=lax" in cookie
    assert "path=/" in cookie
def test_password_change_clears_session_cookie(client):
    login_response = login(client)
    csrf = login_response.json()["csrf_token"]

    response = client.post(
        "/auth/change-password",
        headers={"X-CSRF-Token": csrf},
        json={
            "current_password": "TestAdminPassword@123",
            "new_password": "New-TestAdminPassword@2026!",
        },
    )

    assert response.status_code == 200

    cookie = response.headers["set-cookie"].lower()

    assert "aide_session=" in cookie
    assert "max-age=0" in cookie
    assert "httponly" in cookie
    assert "samesite=lax" in cookie
    assert "path=/" in cookie

    me_response = client.get("/auth/me")
    assert me_response.status_code == 401