
import pytest

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.database import get_connection, initialize_database
from app.auth.models import initialize_auth_tables
from app.auth.routes import router as auth_router
from app.auth.service import create_user
from app.product_routes import router as product_router


PASSWORD = "TestPassword@12345"


@pytest.fixture
def product_client(tmp_path, monkeypatch):
    db_path = tmp_path / "test_product_routes.db"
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

    cursor.execute(
        "INSERT INTO categories (name) VALUES (?)",
        ("Test Category",),
    )
    category_id = cursor.lastrowid

    cursor.execute(
        "INSERT INTO units (name, abbreviation) VALUES (?, ?)",
        ("Piece", "PCS"),
    )
    unit_id = cursor.lastrowid

    connection.commit()
    connection.close()

    app = FastAPI()
    app.include_router(auth_router)
    app.include_router(product_router)

    with TestClient(app) as client:
        yield {
            "client": client,
            "category_id": category_id,
            "unit_id": unit_id,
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


def product_payload(category_id, unit_id, sku="TEST-PROD-001"):
    return {
        "sku": sku,
        "name": "Test Product",
        "brand": "Test Brand",
        "category_id": category_id,
        "stock_unit_id": unit_id,
        "hsn_code": "85369090",
        "mrp_paise": 100000,
        "purchase_cost_paise": 50000,
        "gst_rate_bps": 1800,
        "target_margin_bps": 2000,
        "minimum_margin_bps": 1000,
    }


def create_product(client, category_id, unit_id, role="manager"):
    csrf = login(client, role)

    response = client.post(
        "/products/",
        json=product_payload(category_id, unit_id),
        headers={"X-CSRF-Token": csrf},
    )

    assert response.status_code == 201
    return response.json()["product_id"]


@pytest.mark.parametrize("role", ["admin", "manager", "staff", "viewer"])
def test_product_list_requires_authentication_and_all_roles_can_read(
    product_client, role
):
    client = product_client["client"]

    response = client.get("/products/")
    assert response.status_code == 401

    login(client, role)
    response = client.get("/products/")

    assert response.status_code == 200


@pytest.mark.parametrize("role", ["admin", "manager"])
def test_admin_and_manager_can_create_product(product_client, role):
    client = product_client["client"]
    csrf = login(client, role)

    response = client.post(
        "/products/",
        json=product_payload(
            product_client["category_id"],
            product_client["unit_id"],
        ),
        headers={"X-CSRF-Token": csrf},
    )

    assert response.status_code == 201


@pytest.mark.parametrize("role", ["staff", "viewer"])
def test_staff_and_viewer_cannot_create_product(product_client, role):
    client = product_client["client"]
    csrf = login(client, role)

    response = client.post(
        "/products/",
        json=product_payload(
            product_client["category_id"],
            product_client["unit_id"],
        ),
        headers={"X-CSRF-Token": csrf},
    )

    assert response.status_code == 403


@pytest.mark.parametrize("role", ["admin", "manager"])
def test_admin_and_manager_can_update_product(product_client, role):
    client = product_client["client"]

    product_id = create_product(
        client,
        product_client["category_id"],
        product_client["unit_id"],
    )

    csrf = login(client, role)

    payload = product_payload(
        product_client["category_id"],
        product_client["unit_id"],
    )
    payload["name"] = "Updated Test Product"

    response = client.put(
        f"/products/{product_id}",
        json=payload,
        headers={"X-CSRF-Token": csrf},
    )

    assert response.status_code == 200


@pytest.mark.parametrize("role", ["staff", "viewer"])
def test_staff_and_viewer_cannot_update_product(product_client, role):
    client = product_client["client"]

    product_id = create_product(
        client,
        product_client["category_id"],
        product_client["unit_id"],
    )

    csrf = login(client, role)

    response = client.put(
        f"/products/{product_id}",
        json=product_payload(
            product_client["category_id"],
            product_client["unit_id"],
        ),
        headers={"X-CSRF-Token": csrf},
    )

    assert response.status_code == 403


@pytest.mark.parametrize("role", ["admin", "manager"])
def test_admin_and_manager_can_manage_product_pricing(product_client, role):
    client = product_client["client"]

    product_id = create_product(
        client,
        product_client["category_id"],
        product_client["unit_id"],
    )

    csrf = login(client, role)
    headers = {"X-CSRF-Token": csrf}

    manual_response = client.put(
        f"/products/{product_id}/selling-price/manual",
        json={"selling_price_paise": 70000},
        headers=headers,
    )
    assert manual_response.status_code == 200

    auto_response = client.put(
        f"/products/{product_id}/selling-price/auto",
        headers=headers,
    )
    assert auto_response.status_code == 200


@pytest.mark.parametrize("role", ["staff", "viewer"])
def test_staff_and_viewer_cannot_manage_product_pricing(product_client, role):
    client = product_client["client"]

    product_id = create_product(
        client,
        product_client["category_id"],
        product_client["unit_id"],
    )

    csrf = login(client, role)
    headers = {"X-CSRF-Token": csrf}

    manual_response = client.put(
        f"/products/{product_id}/selling-price/manual",
        json={"selling_price_paise": 70000},
        headers=headers,
    )
    assert manual_response.status_code == 403

    auto_response = client.put(
        f"/products/{product_id}/selling-price/auto",
        headers=headers,
    )
    assert auto_response.status_code == 403


@pytest.mark.parametrize("role", ["admin", "manager"])
def test_admin_and_manager_can_deactivate_product(product_client, role):
    client = product_client["client"]

    product_id = create_product(
        client,
        product_client["category_id"],
        product_client["unit_id"],
    )

    csrf = login(client, role)

    response = client.delete(
        f"/products/{product_id}",
        headers={"X-CSRF-Token": csrf},
    )

    assert response.status_code == 200


@pytest.mark.parametrize("role", ["staff", "viewer"])
def test_staff_and_viewer_cannot_deactivate_product(product_client, role):
    client = product_client["client"]

    product_id = create_product(
        client,
        product_client["category_id"],
        product_client["unit_id"],
    )

    csrf = login(client, role)

    response = client.delete(
        f"/products/{product_id}",
        headers={"X-CSRF-Token": csrf},
    )

    assert response.status_code == 403


def test_product_creation_requires_csrf(product_client):
    client = product_client["client"]
    login(client, "admin")

    response = client.post(
        "/products/",
        json=product_payload(
            product_client["category_id"],
            product_client["unit_id"],
        ),
    )

    assert response.status_code == 403


def test_product_detail_requires_authentication(product_client):
    client = product_client["client"]

    product_id = create_product(
        client,
        product_client["category_id"],
        product_client["unit_id"],
    )

    # Remove the manager session created by create_product().
    client.cookies.clear()

    response = client.get(f"/products/{product_id}")

    assert response.status_code == 401


@pytest.mark.parametrize(
    "role",
    ["admin", "manager", "staff", "viewer"],
)
def test_all_roles_can_read_product_detail(product_client, role):
    client = product_client["client"]

    product_id = create_product(
        client,
        product_client["category_id"],
        product_client["unit_id"],
    )

    login(client, role)

    response = client.get(f"/products/{product_id}")

    assert response.status_code == 200