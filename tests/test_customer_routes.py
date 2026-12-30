import pytest

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.database import initialize_database
from app.auth.models import initialize_auth_tables
from app.auth.routes import router as auth_router
from app.auth.service import create_user
from app.customer_routes import router as customer_router


PASSWORD = "TestPassword@12345"


@pytest.fixture
def customer_client(tmp_path, monkeypatch):
    db_path = tmp_path / "test_customer_routes.db"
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
    app.include_router(customer_router)

    with TestClient(app) as client:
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


def customer_payload():
    return {
        "name": "Test Customer",
        "phone": "9876543210",
        "gstin": "36ABCDE1234F1Z5",
        "address": "Hyderabad",
        "state": "Telangana",
        "pincode": "500001",
    }


def test_customer_list_requires_authentication(customer_client):
    response = customer_client["client"].get("/customers/")

    assert response.status_code == 401


def test_viewer_can_read_customers(customer_client):
    client = customer_client["client"]
    login(client, "viewer")

    response = client.get("/customers/")

    assert response.status_code == 200
    assert response.json()["total_customers"] == 0


def test_customer_creation_requires_authentication(customer_client):
    response = customer_client["client"].post(
        "/customers/",
        json=customer_payload(),
    )

    assert response.status_code == 401


def test_viewer_cannot_create_customer(customer_client):
    client = customer_client["client"]
    csrf = login(client, "viewer")

    response = client.post(
        "/customers/",
        json=customer_payload(),
        headers={"X-CSRF-Token": csrf},
    )

    assert response.status_code == 403


def test_customer_creation_requires_csrf(customer_client):
    client = customer_client["client"]
    login(client, "staff")

    response = client.post(
        "/customers/",
        json=customer_payload(),
    )

    assert response.status_code == 403


def test_staff_can_create_customer(customer_client):
    client = customer_client["client"]
    csrf = login(client, "staff")

    response = client.post(
        "/customers/",
        json=customer_payload(),
        headers={"X-CSRF-Token": csrf},
    )

    assert response.status_code == 200
    assert response.json()["message"] == "Customer created successfully"
    assert response.json()["name"] == "Test Customer"

    customers = client.get("/customers/")

    assert customers.status_code == 200
    assert customers.json()["total_customers"] == 1
    assert customers.json()["customers"][0]["gstin"] == "36ABCDE1234F1Z5"


@pytest.mark.parametrize(
    "field,value",
    [
        ("gstin", "INVALID"),
        ("pincode", "12345"),
        ("pincode", "ABCDEF"),
    ],
)
def test_customer_rejects_invalid_fields(
    customer_client,
    field,
    value,
):
    client = customer_client["client"]
    csrf = login(client, "staff")

    payload = customer_payload()
    payload[field] = value

    response = client.post(
        "/customers/",
        json=payload,
        headers={"X-CSRF-Token": csrf},
    )

    assert response.status_code == 422


def test_customer_list_does_not_expose_internal_errors(
    customer_client,
    monkeypatch,
):
    class FailingConnection:
        def execute(self, *args, **kwargs):
            raise RuntimeError("Sensitive database details")

        def close(self):
            pass

    monkeypatch.setattr(
        "app.customer_routes.get_connection",
        lambda: FailingConnection(),
    )

    client = customer_client["client"]
    login(client, "viewer")

    response = client.get("/customers/")

    assert response.status_code == 500
    assert "Sensitive database details" not in response.text
    assert response.json()["detail"] == "Unable to retrieve customers."


def test_duplicate_gstin_is_rejected(customer_client):
    client = customer_client["client"]
    csrf = login(client, "staff")

    first_payload = customer_payload()

    first_response = client.post(
        "/customers/",
        json=first_payload,
        headers={"X-CSRF-Token": csrf},
    )

    assert first_response.status_code == 200

    duplicate_payload = customer_payload()
    duplicate_payload["name"] = "Another Customer"
    duplicate_payload["gstin"] = "36abcde1234f1z5"

    duplicate_response = client.post(
        "/customers/",
        json=duplicate_payload,
        headers={"X-CSRF-Token": csrf},
    )

    assert duplicate_response.status_code == 409
    assert duplicate_response.json()["detail"] == (
        "A customer with this GSTIN already exists."
    )


def test_duplicate_phone_numbers_are_allowed(customer_client):
    client = customer_client["client"]
    csrf = login(client, "staff")

    first_payload = customer_payload()

    first_response = client.post(
        "/customers/",
        json=first_payload,
        headers={"X-CSRF-Token": csrf},
    )

    assert first_response.status_code == 200

    second_payload = customer_payload()
    second_payload["name"] = "Another Customer"
    second_payload["gstin"] = None

    second_response = client.post(
        "/customers/",
        json=second_payload,
        headers={"X-CSRF-Token": csrf},
    )

    assert second_response.status_code == 200

    customers = client.get("/customers/")

    assert customers.json()["total_customers"] == 2


def test_customer_creation_handles_database_connection_failure(
    customer_client,
    monkeypatch,
):
    def failing_connection():
        raise RuntimeError("Sensitive database connection details")

    monkeypatch.setattr(
        "app.customer_routes.get_connection",
        failing_connection,
    )

    client = customer_client["client"]
    csrf = login(client, "staff")

    response = client.post(
        "/customers/",
        json=customer_payload(),
        headers={"X-CSRF-Token": csrf},
    )

    assert response.status_code == 500
    assert "Sensitive database connection details" not in response.text
    assert response.json()["detail"] == "Unable to create customer."


@pytest.mark.parametrize(
    "role",
    ["admin", "manager"],
)
def test_admin_and_manager_can_create_customer(
    customer_client,
    role,
):
    client = customer_client["client"]
    csrf = login(client, role)

    response = client.post(
        "/customers/",
        json=customer_payload(),
        headers={"X-CSRF-Token": csrf},
    )

    assert response.status_code == 200
    assert response.json()["name"] == "Test Customer"


@pytest.mark.parametrize(
    "role",
    ["admin", "manager"],
)
def test_admin_and_manager_can_read_customers(
    customer_client,
    role,
):
    client = customer_client["client"]
    login(client, role)

    response = client.get("/customers/")

    assert response.status_code == 200
    assert response.json()["total_customers"] == 0


@pytest.mark.parametrize(
    "role",
    ["admin", "manager", "staff", "viewer"],
)
def test_all_roles_can_read_customers(
    customer_client,
    role,
):
    client = customer_client["client"]
    login(client, role)

    response = client.get("/customers/")

    assert response.status_code == 200
    assert response.json()["total_customers"] == 0