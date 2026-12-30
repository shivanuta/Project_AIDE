import pytest

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.database import get_connection, initialize_database
from app.auth.models import initialize_auth_tables
from app.auth.routes import router as auth_router
from app.auth.service import create_user
from app.company_routes import router as company_router


PASSWORD = "TestCompanyPassword@123"


@pytest.fixture
def company_client(tmp_path, monkeypatch):
    db_path = tmp_path / "test_company_security.db"

    monkeypatch.setattr(
        "app.database.DB_PATH",
        db_path,
    )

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
    app.include_router(company_router)

    return TestClient(app)


def login_as(client, role):
    response = client.post(
        "/auth/login",
        json={
            "username": role,
            "password": PASSWORD,
        },
    )

    assert response.status_code == 200

    return response.json()["csrf_token"]


COMPANY_PAYLOAD = {
    "legal_name": "Vajraa Building Solutions",
    "gstin": "36ABCDE1234F1Z5",
    "address": "Hyderabad",
    "city": "Hyderabad",
    "state": "Telangana",
    "pincode": "500001",
    "logo_path": None,
}


# --------------------------------------------------
# Authentication Tests
# --------------------------------------------------

def test_company_get_requires_login(company_client):
    response = company_client.get("/company/")

    assert response.status_code == 401


def test_company_update_requires_login(company_client):
    response = company_client.put(
        "/company/",
        json=COMPANY_PAYLOAD,
    )

    assert response.status_code == 401


# --------------------------------------------------
# Read Permission Tests
# --------------------------------------------------

@pytest.mark.parametrize(
    "role",
    ["admin", "manager", "viewer"],
)
def test_authorized_roles_can_read_company(
    company_client,
    role,
):
    login_as(company_client, role)

    response = company_client.get("/company/")

    assert response.status_code == 200


def test_staff_cannot_read_company(company_client):
    login_as(company_client, "staff")

    response = company_client.get("/company/")

    assert response.status_code == 403


# --------------------------------------------------
# Update Permission Tests
# --------------------------------------------------

@pytest.mark.parametrize(
    "role",
    ["admin", "manager"],
)
def test_authorized_roles_can_update_company(
    company_client,
    role,
):
    csrf = login_as(company_client, role)

    response = company_client.put(
        "/company/",
        json=COMPANY_PAYLOAD,
        headers={"X-CSRF-Token": csrf},
    )

    assert response.status_code == 200


@pytest.mark.parametrize(
    "role",
    ["staff", "viewer"],
)
def test_unauthorized_roles_cannot_update_company(
    company_client,
    role,
):
    csrf = login_as(company_client, role)

    response = company_client.put(
        "/company/",
        json=COMPANY_PAYLOAD,
        headers={"X-CSRF-Token": csrf},
    )

    assert response.status_code == 403


def test_company_update_requires_csrf(company_client):
    login_as(company_client, "manager")

    response = company_client.put(
        "/company/",
        json=COMPANY_PAYLOAD,
    )

    assert response.status_code == 403


# --------------------------------------------------
# Company Profile Data Tests
# --------------------------------------------------

def test_company_update_persists_profile_data(company_client):
    client = company_client
    csrf = login_as(client, "admin")

    response = client.put(
        "/company/",
        json=COMPANY_PAYLOAD,
        headers={"X-CSRF-Token": csrf},
    )

    assert response.status_code == 200

    profile_response = client.get("/company/")

    assert profile_response.status_code == 200

    profile = profile_response.json()

    assert profile["legal_name"] == COMPANY_PAYLOAD["legal_name"]
    assert profile["gstin"] == COMPANY_PAYLOAD["gstin"]
    assert profile["city"] == COMPANY_PAYLOAD["city"]
    assert profile["state"] == COMPANY_PAYLOAD["state"]
    assert profile["pincode"] == COMPANY_PAYLOAD["pincode"]


def test_company_profile_not_found(company_client):
    connection = get_connection()

    connection.execute(
        "DELETE FROM company_profile WHERE id = 1"
    )

    connection.commit()
    connection.close()

    login_as(company_client, "admin")

    response = company_client.get("/company/")

    assert response.status_code == 404
    assert response.json()["detail"] == "Company profile not found"


# --------------------------------------------------
# GSTIN and Pincode Validation Tests
# --------------------------------------------------

@pytest.mark.parametrize(
    "gstin",
    [
        "INVALIDGSTIN123",
        "36abcde1234f1z5",
        "36ABCDE1234F1Z@",
    ],
)
def test_company_update_rejects_invalid_gstin(
    company_client,
    gstin,
):
    csrf = login_as(company_client, "admin")

    payload = COMPANY_PAYLOAD.copy()
    payload["gstin"] = gstin

    response = company_client.put(
        "/company/",
        json=payload,
        headers={"X-CSRF-Token": csrf},
    )

    assert response.status_code == 422


@pytest.mark.parametrize(
    "pincode",
    [
        "50000",
        "5000011",
        "50A001",
        "------",
    ],
)
def test_company_update_rejects_invalid_pincode(
    company_client,
    pincode,
):
    csrf = login_as(company_client, "admin")

    payload = COMPANY_PAYLOAD.copy()
    payload["pincode"] = pincode

    response = company_client.put(
        "/company/",
        json=payload,
        headers={"X-CSRF-Token": csrf},
    )

    assert response.status_code == 422


# --------------------------------------------------
# Company Field Validation Tests
# --------------------------------------------------

@pytest.mark.parametrize(
    "field,value",
    [
        ("legal_name", "   "),
        ("address", "   "),
        ("city", ""),
        ("state", ""),
    ],
)
def test_company_update_rejects_blank_required_fields(
    company_client,
    field,
    value,
):
    csrf = login_as(company_client, "admin")

    payload = COMPANY_PAYLOAD.copy()
    payload[field] = value

    response = company_client.put(
        "/company/",
        json=payload,
        headers={"X-CSRF-Token": csrf},
    )

    assert response.status_code == 422