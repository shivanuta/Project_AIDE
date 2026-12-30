
import pytest

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.database import initialize_database
from app.auth.models import initialize_auth_tables
from app.auth.routes import router as auth_router
from app.auth.service import create_user
from app.supplier_routes import router as supplier_router


PASSWORD = "TestPassword@12345"


@pytest.fixture
def supplier_client(tmp_path, monkeypatch):
    db_path = tmp_path / "test_supplier_routes.db"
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

    app = FastAPI()
    app.include_router(auth_router)
    app.include_router(supplier_router)

    with TestClient(
        app,
        raise_server_exceptions=False,
    ) as client:
        yield {"client": client}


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


def supplier_payload():
    return {
        "name": "Test Supplier",
        "phone": "9876543210",
        "gstin": "36ABCDE1234F1Z5",
        "address": "Hyderabad",
        "contact_person": "Test Contact",
        "email": "supplier@example.com",
        "pan": "ABCDE1234F",
        "state": "Telangana",
        "pincode": "500001",
    }


# --------------------------------------------------
# Authentication and RBAC Tests
# --------------------------------------------------

def test_supplier_list_requires_authentication(supplier_client):
    response = supplier_client["client"].get("/suppliers/")

    assert response.status_code == 401


def test_viewer_can_read_suppliers(supplier_client):
    client = supplier_client["client"]
    login(client, "viewer")

    response = client.get("/suppliers/")

    assert response.status_code == 200
    assert response.json()["total_suppliers"] == 0


def test_staff_can_read_suppliers(supplier_client):
    client = supplier_client["client"]
    login(client, "staff")

    response = client.get("/suppliers/")

    assert response.status_code == 200


def test_supplier_creation_requires_authentication(supplier_client):
    response = supplier_client["client"].post(
        "/suppliers/",
        json=supplier_payload(),
    )

    assert response.status_code == 401


def test_viewer_cannot_create_supplier(supplier_client):
    client = supplier_client["client"]
    csrf = login(client, "viewer")

    response = client.post(
        "/suppliers/",
        json=supplier_payload(),
        headers={"X-CSRF-Token": csrf},
    )

    assert response.status_code == 403


def test_staff_cannot_create_supplier(supplier_client):
    client = supplier_client["client"]
    csrf = login(client, "staff")

    response = client.post(
        "/suppliers/",
        json=supplier_payload(),
        headers={"X-CSRF-Token": csrf},
    )

    assert response.status_code == 403


def test_supplier_creation_requires_csrf(supplier_client):
    client = supplier_client["client"]
    login(client, "manager")

    response = client.post(
        "/suppliers/",
        json=supplier_payload(),
    )

    assert response.status_code == 403


def test_manager_can_create_supplier(supplier_client):
    client = supplier_client["client"]
    csrf = login(client, "manager")

    response = client.post(
        "/suppliers/",
        json=supplier_payload(),
        headers={"X-CSRF-Token": csrf},
    )

    assert response.status_code == 201
    assert response.json()["message"] == "Supplier created successfully"


# --------------------------------------------------
# GSTIN and PAN Duplicate Tests
# --------------------------------------------------

def test_duplicate_gstin_is_rejected(supplier_client):
    client = supplier_client["client"]
    csrf = login(client, "manager")
    headers = {"X-CSRF-Token": csrf}

    first = client.post(
        "/suppliers/",
        json=supplier_payload(),
        headers=headers,
    )

    assert first.status_code == 201

    payload = supplier_payload()
    payload["name"] = "Another Supplier"
    payload["pan"] = None
    payload["gstin"] = "36abcde1234f1z5"

    duplicate = client.post(
        "/suppliers/",
        json=payload,
        headers=headers,
    )

    assert duplicate.status_code == 409


def test_duplicate_pan_is_rejected(supplier_client):
    client = supplier_client["client"]
    csrf = login(client, "manager")
    headers = {"X-CSRF-Token": csrf}

    first = client.post(
        "/suppliers/",
        json=supplier_payload(),
        headers=headers,
    )

    assert first.status_code == 201

    payload = supplier_payload()
    payload["name"] = "Another Supplier"
    payload["gstin"] = None
    payload["pan"] = "abcde1234f"

    duplicate = client.post(
        "/suppliers/",
        json=payload,
        headers=headers,
    )

    assert duplicate.status_code == 409


# --------------------------------------------------
# Input Validation Tests
# --------------------------------------------------

@pytest.mark.parametrize(
    "field,value",
    [
        ("email", "invalid-email"),
        ("gstin", "INVALID"),
        ("pan", "INVALID"),
    ],
)
def test_supplier_rejects_invalid_fields(
    supplier_client,
    field,
    value,
):
    client = supplier_client["client"]
    csrf = login(client, "manager")

    payload = supplier_payload()
    payload[field] = value

    response = client.post(
        "/suppliers/",
        json=payload,
        headers={"X-CSRF-Token": csrf},
    )

    assert response.status_code == 422


# --------------------------------------------------
# Update and Deactivation CSRF Tests
# --------------------------------------------------

def test_supplier_update_requires_csrf(supplier_client):
    client = supplier_client["client"]
    csrf = login(client, "manager")

    created = client.post(
        "/suppliers/",
        json=supplier_payload(),
        headers={"X-CSRF-Token": csrf},
    )

    assert created.status_code == 201

    supplier_id = created.json()["supplier_id"]

    response = client.put(
        f"/suppliers/{supplier_id}",
        json=supplier_payload(),
    )

    assert response.status_code == 403


def test_supplier_deactivation_requires_csrf(supplier_client):
    client = supplier_client["client"]
    csrf = login(client, "manager")

    created = client.post(
        "/suppliers/",
        json=supplier_payload(),
        headers={"X-CSRF-Token": csrf},
    )

    assert created.status_code == 201

    supplier_id = created.json()["supplier_id"]

    response = client.delete(
        f"/suppliers/{supplier_id}",
    )

    assert response.status_code == 403


# --------------------------------------------------
# Soft Delete Tests
# --------------------------------------------------

def test_deactivated_supplier_is_not_in_active_list(supplier_client):
    client = supplier_client["client"]
    csrf = login(client, "manager")
    headers = {"X-CSRF-Token": csrf}

    created = client.post(
        "/suppliers/",
        json=supplier_payload(),
        headers=headers,
    )

    assert created.status_code == 201

    supplier_id = created.json()["supplier_id"]

    deleted = client.delete(
        f"/suppliers/{supplier_id}",
        headers=headers,
    )

    assert deleted.status_code == 200

    listing = client.get("/suppliers/")

    assert listing.status_code == 200
    assert listing.json()["total_suppliers"] == 0

    detail = client.get(f"/suppliers/{supplier_id}")

    assert detail.status_code == 404


# --------------------------------------------------
# Database Error Handling Tests
# --------------------------------------------------

def test_supplier_creation_handles_database_connection_failure(
    supplier_client,
    monkeypatch,
):
    def failing_connection():
        raise RuntimeError("Sensitive database connection details")

    monkeypatch.setattr(
        "app.supplier_routes.get_connection",
        failing_connection,
    )

    client = supplier_client["client"]
    csrf = login(client, "manager")

    response = client.post(
        "/suppliers/",
        json=supplier_payload(),
        headers={"X-CSRF-Token": csrf},
    )

    assert response.status_code == 500
    assert "Sensitive database connection details" not in response.text
    assert response.json()["detail"] == "Unable to create supplier"
def test_database_unique_index_prevents_duplicate_gstin(
    supplier_client,
    monkeypatch,
):
    client = supplier_client["client"]
    csrf = login(client, "manager")
    headers = {"X-CSRF-Token": csrf}

    first = client.post(
        "/suppliers/",
        json=supplier_payload(),
        headers=headers,
    )

    assert first.status_code == 201

    # Simulate a race condition by bypassing the pre-insert check.
    monkeypatch.setattr(
        "app.supplier_routes.check_duplicate_supplier",
        lambda *args, **kwargs: None,
    )

    payload = supplier_payload()
    payload["name"] = "Concurrent Supplier"
    payload["pan"] = None

    response = client.post(
        "/suppliers/",
        json=payload,
        headers=headers,
    )

    assert response.status_code == 409
    assert response.json()["detail"] == (
        "A supplier with this GSTIN already exists"
    )

def test_manager_can_update_supplier(supplier_client):
    client = supplier_client["client"]
    csrf = login(client, "manager")
    headers = {"X-CSRF-Token": csrf}

    created = client.post(
        "/suppliers/",
        json=supplier_payload(),
        headers=headers,
    )

    assert created.status_code == 201
    supplier_id = created.json()["supplier_id"]

    updated_payload = supplier_payload()
    updated_payload["name"] = "Updated Supplier"
    updated_payload["phone"] = "9123456780"

    response = client.put(
        f"/suppliers/{supplier_id}",
        json=updated_payload,
        headers=headers,
    )

    assert response.status_code == 200
    assert response.json()["message"] == "Supplier updated successfully"

    detail = client.get(f"/suppliers/{supplier_id}")

    assert detail.status_code == 200
    assert detail.json()["name"] == "Updated Supplier"
    assert detail.json()["phone"] == "9123456780"


def test_supplier_update_rejects_duplicate_gstin(supplier_client):
    client = supplier_client["client"]
    csrf = login(client, "manager")
    headers = {"X-CSRF-Token": csrf}

    first = client.post(
        "/suppliers/",
        json=supplier_payload(),
        headers=headers,
    )
    assert first.status_code == 201

    second_payload = supplier_payload()
    second_payload["name"] = "Second Supplier"
    second_payload["gstin"] = "27ABCDE1234F1Z5"
    second_payload["pan"] = "FGHIJ5678K"

    second = client.post(
        "/suppliers/",
        json=second_payload,
        headers=headers,
    )
    assert second.status_code == 201

    second_id = second.json()["supplier_id"]

    update_payload = second_payload.copy()
    update_payload["gstin"] = "36ABCDE1234F1Z5"
    update_payload["pan"] = None

    response = client.put(
        f"/suppliers/{second_id}",
        json=update_payload,
        headers=headers,
    )

    assert response.status_code == 409
    assert response.json()["detail"] == (
        "A supplier with this GSTIN already exists"
    )


def test_supplier_update_rejects_duplicate_pan(supplier_client):
    client = supplier_client["client"]
    csrf = login(client, "manager")
    headers = {"X-CSRF-Token": csrf}

    first = client.post(
        "/suppliers/",
        json=supplier_payload(),
        headers=headers,
    )
    assert first.status_code == 201

    second_payload = supplier_payload()
    second_payload["name"] = "Second Supplier"
    second_payload["gstin"] = "27ABCDE1234F1Z5"
    second_payload["pan"] = "FGHIJ5678K"

    second = client.post(
        "/suppliers/",
        json=second_payload,
        headers=headers,
    )
    assert second.status_code == 201

    second_id = second.json()["supplier_id"]

    update_payload = second_payload.copy()
    update_payload["gstin"] = None
    update_payload["pan"] = "ABCDE1234F"

    response = client.put(
        f"/suppliers/{second_id}",
        json=update_payload,
        headers=headers,
    )

    assert response.status_code == 409
    assert response.json()["detail"] == (
        "A supplier with this PAN already exists"
    )


def test_supplier_update_handles_database_connection_failure(
    supplier_client,
    monkeypatch,
):
    def failing_connection():
        raise RuntimeError("Sensitive database connection details")

    monkeypatch.setattr(
        "app.supplier_routes.get_connection",
        failing_connection,
    )

    client = supplier_client["client"]
    csrf = login(client, "manager")

    response = client.put(
        "/suppliers/1",
        json=supplier_payload(),
        headers={"X-CSRF-Token": csrf},
    )

    assert response.status_code == 500
    assert "Sensitive database connection details" not in response.text
    assert response.json()["detail"] == "Unable to update supplier"
def test_database_unique_index_prevents_duplicate_gstin_on_update(
    supplier_client, monkeypatch
):
    client = supplier_client["client"]
    csrf = login(client, "manager")

    first = client.post(
        "/suppliers/",
        json=supplier_payload(),
        headers={"X-CSRF-Token": csrf},
    )
    assert first.status_code == 201

    second_payload = supplier_payload()
    second_payload["gstin"] = "27ABCDE1234F1Z5"
    second_payload["pan"] = "FGHIJ5678K"

    second = client.post(
        "/suppliers/",
        json=second_payload,
        headers={"X-CSRF-Token": csrf},
    )
    assert second.status_code == 201

    monkeypatch.setattr(
        "app.supplier_routes.check_duplicate_supplier",
        lambda *args, **kwargs: None,
    )

    update_payload = supplier_payload()
    update_payload["pan"] = None

    response = client.put(
        f"/suppliers/{second.json()['supplier_id']}",
        json=update_payload,
        headers={"X-CSRF-Token": csrf},
    )

    assert response.status_code == 409
    assert response.json()["detail"] == (
        "A supplier with this GSTIN already exists"
    )

@pytest.mark.parametrize(
    "role",
    ["admin"],
)
def test_admin_can_create_supplier(supplier_client, role):
    client = supplier_client["client"]
    csrf = login(client, role)

    response = client.post(
        "/suppliers/",
        json=supplier_payload(),
        headers={"X-CSRF-Token": csrf},
    )

    assert response.status_code == 201


@pytest.mark.parametrize(
    "role",
    ["admin"],
)
def test_admin_can_update_supplier(supplier_client, role):
    client = supplier_client["client"]
    csrf = login(client, role)
    headers = {"X-CSRF-Token": csrf}

    created = client.post(
        "/suppliers/",
        json=supplier_payload(),
        headers=headers,
    )

    assert created.status_code == 201
    supplier_id = created.json()["supplier_id"]

    payload = supplier_payload()
    payload["name"] = "Admin Updated Supplier"

    response = client.put(
        f"/suppliers/{supplier_id}",
        json=payload,
        headers=headers,
    )

    assert response.status_code == 200


@pytest.mark.parametrize(
    "role",
    ["staff", "viewer"],
)
def test_staff_and_viewer_cannot_update_supplier(
    supplier_client,
    role,
):
    client = supplier_client["client"]

    manager_csrf = login(client, "manager")
    created = client.post(
        "/suppliers/",
        json=supplier_payload(),
        headers={"X-CSRF-Token": manager_csrf},
    )

    assert created.status_code == 201
    supplier_id = created.json()["supplier_id"]

    csrf = login(client, role)

    response = client.put(
        f"/suppliers/{supplier_id}",
        json=supplier_payload(),
        headers={"X-CSRF-Token": csrf},
    )

    assert response.status_code == 403


@pytest.mark.parametrize(
    "role",
    ["staff", "viewer"],
)
def test_staff_and_viewer_cannot_delete_supplier(
    supplier_client,
    role,
):
    client = supplier_client["client"]

    manager_csrf = login(client, "manager")
    created = client.post(
        "/suppliers/",
        json=supplier_payload(),
        headers={"X-CSRF-Token": manager_csrf},
    )

    assert created.status_code == 201
    supplier_id = created.json()["supplier_id"]

    csrf = login(client, role)

    response = client.delete(
        f"/suppliers/{supplier_id}",
        headers={"X-CSRF-Token": csrf},
    )

    assert response.status_code == 403
def test_supplier_detail_requires_authentication(supplier_client):
    client = supplier_client["client"]

    manager_csrf = login(client, "manager")

    created = client.post(
        "/suppliers/",
        json=supplier_payload(),
        headers={"X-CSRF-Token": manager_csrf},
    )

    assert created.status_code == 201
    supplier_id = created.json()["supplier_id"]

    client.cookies.clear()

    response = client.get(f"/suppliers/{supplier_id}")

    assert response.status_code == 401
@pytest.mark.parametrize(
    "role",
    ["admin", "manager", "staff", "viewer"],
)
def test_all_roles_can_read_supplier_detail(
    supplier_client,
    role,
):
    client = supplier_client["client"]

    manager_csrf = login(client, "manager")

    created = client.post(
        "/suppliers/",
        json=supplier_payload(),
        headers={"X-CSRF-Token": manager_csrf},
    )

    assert created.status_code == 201
    supplier_id = created.json()["supplier_id"]

    login(client, role)

    response = client.get(f"/suppliers/{supplier_id}")

    assert response.status_code == 200
    assert response.json()["name"] == "Test Supplier"
@pytest.mark.parametrize(
    "role",
    ["admin", "manager"],
)
def test_admin_and_manager_can_delete_supplier(
    supplier_client,
    role,
):
    client = supplier_client["client"]

    manager_csrf = login(client, "manager")

    created = client.post(
        "/suppliers/",
        json=supplier_payload(),
        headers={"X-CSRF-Token": manager_csrf},
    )

    assert created.status_code == 201
    supplier_id = created.json()["supplier_id"]

    csrf = login(client, role)

    response = client.delete(
        f"/suppliers/{supplier_id}",
        headers={"X-CSRF-Token": csrf},
    )

    assert response.status_code == 200
    assert response.json()["message"] == "Supplier deactivated successfully"