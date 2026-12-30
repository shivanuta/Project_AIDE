import pytest

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.database import get_connection, initialize_database
from app.auth.models import initialize_auth_tables
from app.auth.routes import router as auth_router
from app.auth.service import create_user
from app.wire_routes import router as wire_router


PASSWORD = "TestPassword@12345"


@pytest.fixture
def wire_client(tmp_path, monkeypatch):
    db_path = tmp_path / "test_wire_routes.db"
    monkeypatch.setattr("app.database.DB_PATH", db_path)

    initialize_database()
    initialize_auth_tables()

    for role in ("admin", "manager", "staff", "viewer"):
        create_user(
            username=role,
            display_name=f"Test {role.title()}",
            password=PASSWORD,
            role=role,
        )

    connection = get_connection()
    cursor = connection.cursor()

    brand_ids = {}
    for name in ("Test Brand One", "Test Brand Two"):
        cursor.execute(
            "INSERT INTO brands (name) VALUES (?)",
            (name,),
        )
        brand_ids[name] = cursor.lastrowid

    cursor.execute(
        "INSERT INTO brands (name, is_active) VALUES (?, 0)",
        ("Inactive Brand",),
    )
    inactive_brand_id = cursor.lastrowid

    connection.commit()
    connection.close()

    app = FastAPI()
    app.include_router(auth_router)
    app.include_router(wire_router)

    with TestClient(app) as client:
        yield {
            "client": client,
            "brand_ids": brand_ids,
            "inactive_brand_id": inactive_brand_id,
        }


def login(client, role):
    response = client.post(
        "/auth/login",
        json={
            "username": role,
            "password": PASSWORD,
        },
    )

    assert response.status_code == 200
    return response.json()["csrf_token"]


def wire_payload(brand_id, name="Class 2"):
    return {
        "brand_id": brand_id,
        "name": name,
        "description": "Test wire series",
    }


def create_wire_series(client, brand_id, role="manager", name="Class 2"):
    csrf = login(client, role)

    response = client.post(
        "/wire-series/",
        json=wire_payload(brand_id, name),
        headers={"X-CSRF-Token": csrf},
    )

    return response


def test_wire_series_list_requires_authentication(wire_client):
    client = wire_client["client"]

    response = client.get("/wire-series/")

    assert response.status_code == 401


def test_wire_series_create_requires_authentication(wire_client):
    client = wire_client["client"]
    brand_id = wire_client["brand_ids"]["Test Brand One"]

    response = client.post(
        "/wire-series/",
        json=wire_payload(brand_id),
    )

    assert response.status_code == 401


@pytest.mark.parametrize("role", ["admin", "manager"])
def test_admin_and_manager_can_create_wire_series(wire_client, role):
    client = wire_client["client"]
    brand_id = wire_client["brand_ids"]["Test Brand One"]

    response = create_wire_series(
        client,
        brand_id,
        role=role,
    )

    assert response.status_code == 200
    assert response.json()["brand_id"] == brand_id
    assert response.json()["name"] == "Class 2"


@pytest.mark.parametrize("role", ["staff", "viewer"])
def test_staff_and_viewer_cannot_create_wire_series(wire_client, role):
    client = wire_client["client"]
    brand_id = wire_client["brand_ids"]["Test Brand One"]
    csrf = login(client, role)

    response = client.post(
        "/wire-series/",
        json=wire_payload(brand_id),
        headers={"X-CSRF-Token": csrf},
    )

    assert response.status_code == 403


@pytest.mark.parametrize("role", ["admin", "manager", "staff", "viewer"])
def test_all_roles_can_read_wire_series(wire_client, role):
    client = wire_client["client"]
    brand_id = wire_client["brand_ids"]["Test Brand One"]

    create_response = create_wire_series(client, brand_id)
    assert create_response.status_code == 200

    login(client, role)

    response = client.get("/wire-series/")

    assert response.status_code == 200
    assert len(response.json()) == 1


def test_wire_series_create_requires_csrf(wire_client):
    client = wire_client["client"]
    brand_id = wire_client["brand_ids"]["Test Brand One"]

    login(client, "manager")

    response = client.post(
        "/wire-series/",
        json=wire_payload(brand_id),
    )

    assert response.status_code == 403


def test_inactive_brand_cannot_be_used(wire_client):
    client = wire_client["client"]
    brand_id = wire_client["inactive_brand_id"]

    response = create_wire_series(client, brand_id)

    assert response.status_code == 404


@pytest.mark.parametrize("name", ["", "   "])
def test_wire_series_rejects_blank_name(wire_client, name):
    client = wire_client["client"]
    brand_id = wire_client["brand_ids"]["Test Brand One"]
    csrf = login(client, "manager")

    response = client.post(
        "/wire-series/",
        json=wire_payload(brand_id, name),
        headers={"X-CSRF-Token": csrf},
    )

    assert response.status_code == 422


def test_wire_series_rejects_oversized_name(wire_client):
    client = wire_client["client"]
    brand_id = wire_client["brand_ids"]["Test Brand One"]
    csrf = login(client, "manager")

    response = client.post(
        "/wire-series/",
        json=wire_payload(brand_id, "A" * 101),
        headers={"X-CSRF-Token": csrf},
    )

    assert response.status_code == 422


def test_duplicate_wire_series_is_rejected(wire_client):
    client = wire_client["client"]
    brand_id = wire_client["brand_ids"]["Test Brand One"]

    first = create_wire_series(client, brand_id)
    second = create_wire_series(client, brand_id)

    assert first.status_code == 200
    assert second.status_code == 409


def test_same_series_name_allowed_for_different_brands(wire_client):
    client = wire_client["client"]
    first_brand = wire_client["brand_ids"]["Test Brand One"]
    second_brand = wire_client["brand_ids"]["Test Brand Two"]

    first = create_wire_series(client, first_brand)
    second = create_wire_series(client, second_brand)

    assert first.status_code == 200
    assert second.status_code == 200


def test_wire_series_can_be_filtered_by_brand(wire_client):
    client = wire_client["client"]
    first_brand = wire_client["brand_ids"]["Test Brand One"]
    second_brand = wire_client["brand_ids"]["Test Brand Two"]

    create_wire_series(client, first_brand, name="Class 2")
    create_wire_series(client, second_brand, name="Class 5")

    login(client, "manager")

    response = client.get(
        "/wire-series/",
        params={"brand_id": first_brand},
    )

    assert response.status_code == 200
    assert len(response.json()) == 1
    assert response.json()[0]["brand_id"] == first_brand