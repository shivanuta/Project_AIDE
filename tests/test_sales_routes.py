
import pytest

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.database import get_connection, initialize_database
from app.auth.models import initialize_auth_tables
from app.auth.routes import router as auth_router
from app.auth.service import create_user
from app.sales_routes import router as sales_router


PASSWORD = "TestPassword@12345"


@pytest.fixture
def sales_client(tmp_path, monkeypatch):
    db_path = tmp_path / "test_sales_routes.db"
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

    cursor.execute(
        """
        INSERT INTO customers (name, state)
        VALUES (?, ?)
        """,
        ("Test Customer", "Telangana"),
    )
    customer_id = cursor.lastrowid

    cursor.execute(
        """
        INSERT INTO products (
            sku,
            name,
            category_id,
            stock_unit_id,
            mrp_paise,
            purchase_cost_paise,
            selling_price_paise,
            gst_rate_bps,
            target_margin_bps,
            minimum_margin_bps,
            is_active
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1)
        """,
        (
            "SALE-TEST-001",
            "Test Sales Product",
            category_id,
            unit_id,
            15000,
            5000,
            10000,
            1800,
            2000,
            0,
        ),
    )
    product_id = cursor.lastrowid

    cursor.execute(
        """
        INSERT INTO stock_movements (
            product_id,
            movement_type,
            quantity,
            reference_type,
            reason
        )
        VALUES (?, ?, ?, ?, ?)
        """,
        (
            product_id,
            "PURCHASE",
            10,
            "TEST",
            "Initial test stock",
        ),
    )

    connection.commit()
    connection.close()

    app = FastAPI()
    app.include_router(auth_router)
    app.include_router(sales_router)

    with TestClient(app) as client:
        yield {
            "client": client,
            "customer_id": customer_id,
            "product_id": product_id,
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


def sale_payload(data, invoice_number="SALE-INV-001"):
    return {
        "invoice_number": invoice_number,
        "customer_id": data["customer_id"],
        "invoice_date": "2026-12-28",
        "items": [
            {
                "product_id": data["product_id"],
                "quantity": 2,
                "discount_bps": 0,
            }
        ],
    }


def create_sale(data, role="admin", invoice_number="SALE-INV-001"):
    client = data["client"]
    csrf = login(client, role)

    return client.post(
        "/sales/",
        json=sale_payload(data, invoice_number),
        headers={"X-CSRF-Token": csrf},
    )


def test_sales_list_requires_authentication(sales_client):
    response = sales_client["client"].get("/sales/")

    assert response.status_code == 401


def test_viewer_can_read_sales(sales_client):
    client = sales_client["client"]
    login(client, "viewer")

    response = client.get("/sales/")

    assert response.status_code == 200
    assert response.json()["total_invoices"] == 0


def test_sale_details_require_authentication(sales_client):
    response = sales_client["client"].get("/sales/1")

    assert response.status_code == 401


def test_viewer_cannot_create_sale(sales_client):
    client = sales_client["client"]
    csrf = login(client, "viewer")

    response = client.post(
        "/sales/",
        json=sale_payload(sales_client),
        headers={"X-CSRF-Token": csrf},
    )

    assert response.status_code == 403


def test_sale_creation_requires_csrf(sales_client):
    client = sales_client["client"]
    login(client, "staff")

    response = client.post(
        "/sales/",
        json=sale_payload(sales_client),
    )

    assert response.status_code == 403


def test_staff_can_create_sale_and_update_stock(sales_client):
    response = create_sale(sales_client, role="staff")

    assert response.status_code == 200

    result = response.json()

    assert result["invoice_number"] == "SALE-INV-001"
    assert result["supply_type"] == "INTRA_STATE"
    assert result["subtotal_paise"] == 20000
    assert result["gst_amount_paise"] == 3600
    assert result["cgst_paise"] == 1800
    assert result["sgst_paise"] == 1800
    assert result["igst_paise"] == 0
    assert result["total_amount_paise"] == 23600

    connection = get_connection()

    stock = connection.execute(
        """
        SELECT SUM(
            CASE
                WHEN movement_type IN (
                    'SALE', 'DAMAGE', 'ADJUSTMENT_OUT'
                )
                THEN -quantity
                ELSE quantity
            END
        )
        FROM stock_movements
        WHERE product_id = ?
        """,
        (sales_client["product_id"],),
    ).fetchone()[0]

    connection.close()

    assert stock == 8


def test_duplicate_invoice_is_rejected(sales_client):
    first = create_sale(
        sales_client,
        role="admin",
        invoice_number="SALE-INV-002",
    )
    assert first.status_code == 200

    second = create_sale(
        sales_client,
        role="admin",
        invoice_number="sale-inv-002",
    )

    assert second.status_code == 409


def test_sale_rejects_insufficient_stock(sales_client):
    client = sales_client["client"]
    csrf = login(client, "staff")

    payload = sale_payload(sales_client)
    payload["items"][0]["quantity"] = 100

    response = client.post(
        "/sales/",
        json=payload,
        headers={"X-CSRF-Token": csrf},
    )

    assert response.status_code == 400
    assert "Insufficient stock" in response.json()["detail"]


def test_manager_can_create_inter_state_sale(sales_client):
    connection = get_connection()

    connection.execute(
        "UPDATE customers SET state = ? WHERE id = ?",
        ("Maharashtra", sales_client["customer_id"]),
    )
    connection.commit()
    connection.close()

    response = create_sale(
        sales_client,
        role="manager",
        invoice_number="SALE-INTER-001",
    )

    assert response.status_code == 200

    result = response.json()

    assert result["supply_type"] == "INTER_STATE"
    assert result["cgst_paise"] == 0
    assert result["sgst_paise"] == 0
    assert result["igst_paise"] == 3600


def test_sale_details_return_created_invoice(sales_client):
    response = create_sale(sales_client, role="admin")
    assert response.status_code == 200

    sale_id = response.json()["sale_id"]

    client = sales_client["client"]
    login(client, "viewer")

    detail_response = client.get(f"/sales/{sale_id}")

    assert detail_response.status_code == 200
    assert detail_response.json()["invoice"]["invoice_number"] == (
        "SALE-INV-001"
    )
    assert len(detail_response.json()["items"]) == 1
