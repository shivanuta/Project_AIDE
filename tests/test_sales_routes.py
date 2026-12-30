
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


# --------------------------------------------------
# Authentication and RBAC Tests
# --------------------------------------------------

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


def test_unauthenticated_user_cannot_create_sale(sales_client):
    client = sales_client["client"]

    response = client.post(
        "/sales/",
        json=sale_payload(sales_client),
    )

    assert response.status_code == 401


@pytest.mark.parametrize("role", ["admin", "manager", "staff"])
def test_admin_manager_and_staff_can_read_sales(sales_client, role):
    client = sales_client["client"]
    login(client, role)

    response = client.get("/sales/")
    assert response.status_code == 200


@pytest.mark.parametrize("role", ["admin", "manager", "staff", "viewer"])
def test_all_authenticated_roles_can_read_sale_details(
    sales_client,
    role,
):
    created = create_sale(sales_client, role="admin")
    assert created.status_code == 200

    sale_id = created.json()["sale_id"]
    client = sales_client["client"]
    login(client, role)

    response = client.get(f"/sales/{sale_id}")

    assert response.status_code == 200
    assert response.json()["invoice"]["invoice_number"] == "SALE-INV-001"


# --------------------------------------------------
# Sales Creation and GST Tests
# --------------------------------------------------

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


def test_admin_can_create_sale(sales_client):
    response = create_sale(sales_client, role="admin")

    assert response.status_code == 200
    assert response.json()["invoice_number"] == "SALE-INV-001"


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


# --------------------------------------------------
# Duplicate and Stock Validation
# --------------------------------------------------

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


def test_duplicate_products_in_one_invoice_are_rejected(sales_client):
    client = sales_client["client"]
    csrf = login(client, "admin")

    payload = sale_payload(sales_client)
    payload["items"].append(payload["items"][0].copy())

    response = client.post(
        "/sales/",
        json=payload,
        headers={"X-CSRF-Token": csrf},
    )

    assert response.status_code == 400
    assert response.json()["detail"] == (
        "Duplicate products are not allowed in one invoice"
    )

    connection = get_connection()
    count = connection.execute(
        "SELECT COUNT(*) FROM sales"
    ).fetchone()[0]
    connection.close()

    assert count == 0


def test_inactive_product_cannot_be_sold(sales_client):
    connection = get_connection()

    connection.execute(
        "UPDATE products SET is_active = 0 WHERE id = ?",
        (sales_client["product_id"],),
    )

    connection.commit()
    connection.close()

    response = create_sale(sales_client, role="admin")

    assert response.status_code == 404
    assert "Active product not found" in response.json()["detail"]


# --------------------------------------------------
# Quantity Validation
# --------------------------------------------------

@pytest.mark.parametrize(
    "quantity",
    [
        0,
        -1,
        "NaN",
        "Infinity",
        "-Infinity",
    ],
    ids=[
        "zero",
        "negative",
        "nan",
        "positive-infinity",
        "negative-infinity",
    ],
)
def test_sale_rejects_invalid_quantities(sales_client, quantity):
    client = sales_client["client"]
    csrf = login(client, "admin")

    payload = sale_payload(sales_client)
    payload["items"][0]["quantity"] = quantity

    response = client.post(
        "/sales/",
        json=payload,
        headers={"X-CSRF-Token": csrf},
    )

    assert response.status_code == 422


@pytest.mark.parametrize(
    "quantity",
    [0.01, 1, 2, 10],
)
def test_sale_accepts_valid_positive_quantities(sales_client, quantity):
    client = sales_client["client"]
    csrf = login(client, "admin")

    payload = sale_payload(sales_client)
    payload["items"][0]["quantity"] = quantity

    response = client.post(
        "/sales/",
        json=payload,
        headers={"X-CSRF-Token": csrf},
    )

    assert response.status_code == 200


# --------------------------------------------------
# Discount Validation
# --------------------------------------------------

@pytest.mark.parametrize("discount", [-1, 10001])
def test_sale_rejects_invalid_discount(sales_client, discount):
    client = sales_client["client"]
    csrf = login(client, "admin")

    payload = sale_payload(sales_client)
    payload["items"][0]["discount_bps"] = discount

    response = client.post(
        "/sales/",
        json=payload,
        headers={"X-CSRF-Token": csrf},
    )

    assert response.status_code == 422


@pytest.mark.parametrize(
    "discount,expected_discount",
    [
        (0, 0),
        (10000, 20000),
    ],
)
def test_sale_accepts_discount_boundaries(
    sales_client,
    discount,
    expected_discount,
):
    client = sales_client["client"]
    csrf = login(client, "admin")

    payload = sale_payload(sales_client)
    payload["items"][0]["discount_bps"] = discount

    response = client.post(
        "/sales/",
        json=payload,
        headers={"X-CSRF-Token": csrf},
    )

    assert response.status_code == 200
    assert response.json()["discount_paise"] == expected_discount


# --------------------------------------------------
# Error Handling and Transaction Rollback
# --------------------------------------------------

def test_sale_creation_does_not_expose_internal_errors(sales_client):
    client = sales_client["client"]
    csrf = login(client, "admin")

    connection = get_connection()

    connection.execute(
        """
        CREATE TRIGGER test_sales_error
        BEFORE INSERT ON sales
        BEGIN
            SELECT RAISE(ABORT, 'SENSITIVE_DB_DETAIL');
        END;
        """
    )

    connection.commit()
    connection.close()

    response = client.post(
        "/sales/",
        json=sale_payload(sales_client),
        headers={"X-CSRF-Token": csrf},
    )

    assert response.status_code == 500
    assert "SENSITIVE_DB_DETAIL" not in response.text


def test_sale_creation_rolls_back_all_records_on_stock_movement_failure(
    sales_client,
):
    client = sales_client["client"]
    csrf = login(client, "admin")

    connection = get_connection()

    connection.execute(
        """
        CREATE TRIGGER test_sale_movement_failure
        BEFORE INSERT ON stock_movements
        WHEN NEW.movement_type = 'SALE'
        BEGIN
            SELECT RAISE(ABORT, 'SIMULATED_STOCK_MOVEMENT_FAILURE');
        END;
        """
    )

    connection.commit()
    connection.close()

    response = client.post(
        "/sales/",
        json=sale_payload(sales_client),
        headers={"X-CSRF-Token": csrf},
    )

    assert response.status_code == 500
    assert "SIMULATED_STOCK_MOVEMENT_FAILURE" not in response.text

    connection = get_connection()

    sales_count = connection.execute(
        "SELECT COUNT(*) FROM sales"
    ).fetchone()[0]

    items_count = connection.execute(
        "SELECT COUNT(*) FROM sales_items"
    ).fetchone()[0]

    sale_movements_count = connection.execute(
        """
        SELECT COUNT(*)
        FROM stock_movements
        WHERE movement_type = 'SALE'
        """
    ).fetchone()[0]

    connection.close()

    assert sales_count == 0
    assert items_count == 0
    assert sale_movements_count == 0