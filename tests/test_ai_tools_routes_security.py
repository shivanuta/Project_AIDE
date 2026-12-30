
import pytest

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.auth.models import initialize_auth_tables
from app.auth.routes import router as auth_router
from app.auth.service import create_user
from app.ai_tools_routes import router as ai_tools_router
from app.database import initialize_database


PASSWORD = "TestPassword@12345"


@pytest.fixture
def ai_tools_client(tmp_path, monkeypatch):
    db_path = tmp_path / "test_ai_tools.db"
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
    app.include_router(ai_tools_router)

    with TestClient(app) as client:
        yield client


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


def calculation_payload(**overrides):
    payload = {
        "quantity": "10",
        "purchase_price": "100",
        "gst_rate": "18",
        "markup_rate": "25",
    }
    payload.update(overrides)
    return payload


def calculate(client, role="manager", payload=None):
    csrf = login(client, role)

    return client.post(
        "/ai-tools/calculate-selling-price",
        json=payload or calculation_payload(),
        headers={"X-CSRF-Token": csrf},
    )


def test_calculation_requires_authentication(ai_tools_client):
    response = ai_tools_client.post(
        "/ai-tools/calculate-selling-price",
        json=calculation_payload(),
    )

    assert response.status_code == 401


@pytest.mark.parametrize("role", ["admin", "manager", "staff"])
def test_authorized_roles_can_calculate_selling_price(
    ai_tools_client, role
):
    response = calculate(ai_tools_client, role)

    assert response.status_code == 200
    assert response.json()["status"] == "success"


def test_viewer_cannot_use_ai_tools(ai_tools_client):
    csrf = login(ai_tools_client, "viewer")

    response = ai_tools_client.post(
        "/ai-tools/calculate-selling-price",
        json=calculation_payload(),
        headers={"X-CSRF-Token": csrf},
    )

    assert response.status_code == 403


def test_calculation_requires_csrf(ai_tools_client):
    login(ai_tools_client, "manager")

    response = ai_tools_client.post(
        "/ai-tools/calculate-selling-price",
        json=calculation_payload(),
    )

    assert response.status_code == 403


@pytest.mark.parametrize(
    "field,value",
    [
        ("quantity", "0"),
        ("quantity", "-1"),
        ("quantity", "NaN"),
        ("quantity", "Infinity"),
        ("quantity", "-Infinity"),
        ("purchase_price", "-1"),
        ("purchase_price", "NaN"),
        ("purchase_price", "Infinity"),
        ("purchase_price", "-Infinity"),
        ("gst_rate", "-1"),
        ("gst_rate", "101"),
        ("gst_rate", "NaN"),
        ("gst_rate", "Infinity"),
        ("markup_rate", "-1"),
        ("markup_rate", "NaN"),
        ("markup_rate", "Infinity"),
    ],
)
def test_invalid_numeric_inputs_are_rejected(
    ai_tools_client, field, value
):
    payload = calculation_payload(**{field: value})

    response = calculate(
        ai_tools_client,
        payload=payload,
    )

    assert response.status_code == 422


@pytest.mark.parametrize(
    "field,value",
    [
        ("quantity", "0.01"),
        ("quantity", "1"),
        ("quantity", "10"),
        ("purchase_price", "0"),
        ("purchase_price", "100.50"),
        ("gst_rate", "0"),
        ("gst_rate", "18"),
        ("gst_rate", "100"),
        ("markup_rate", "0"),
        ("markup_rate", "25"),
        ("markup_rate", "100"),
    ],
)
def test_valid_numeric_boundaries_are_accepted(
    ai_tools_client, field, value
):
    payload = calculation_payload(**{field: value})

    response = calculate(
        ai_tools_client,
        payload=payload,
    )

    assert response.status_code == 200


def test_calculation_returns_expected_financial_values(ai_tools_client):
    response = calculate(ai_tools_client)

    assert response.status_code == 200

    calculation = response.json()["calculation"]

    assert calculation["purchase_subtotal"] == "1000.00"
    assert calculation["input_gst"] == "180.00"
    assert calculation["purchase_total_including_gst"] == "1180.00"

    assert calculation["selling_price_per_unit_excluding_gst"] == "125.00"
    assert calculation["selling_subtotal"] == "1250.00"
    assert calculation["output_gst"] == "225.00"
    assert calculation["selling_total_including_gst"] == "1475.00"
    assert calculation["gross_profit_before_gst"] == "250.00"


def test_invalid_input_does_not_return_internal_error_details(
    ai_tools_client,
):
    payload = calculation_payload(quantity="NaN")

    response = calculate(
        ai_tools_client,
        payload=payload,
    )

    assert response.status_code == 422
    assert "Traceback" not in response.text
def test_extremely_large_quantity_returns_controlled_422(ai_tools_client):
    payload = calculation_payload(quantity="1e100")

    response = calculate(
        ai_tools_client,
        payload=payload,
    )

    assert response.status_code == 422
    assert response.json()["detail"] == (
        "Amount exceeds supported calculation precision"
    )