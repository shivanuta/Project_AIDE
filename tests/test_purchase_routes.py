
import pytest
from pydantic import ValidationError

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.database import get_connection, initialize_database
from app.auth.models import initialize_auth_tables
from app.auth.routes import router as auth_router
from app.auth.service import create_user
from app.purchase_routes import PurchaseItemCreate, router as purchase_router


PASSWORD = "TestPassword@12345"


@pytest.fixture
def purchase_client(tmp_path, monkeypatch):
    db_path = tmp_path / "test_purchase_routes.db"

    monkeypatch.setattr("app.database.DB_PATH", db_path)

    initialize_database()
    initialize_auth_tables()

    roles = ("admin", "manager", "staff", "viewer")

    for role in roles:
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
        INSERT INTO suppliers (name, is_active)
        VALUES (?, 1)
        """,
        ("Test Supplier",),
    )
    supplier_id = cursor.lastrowid

    cursor.execute(
        """
        INSERT INTO products (
            sku,
            name,
            category_id,
            stock_unit_id,
            mrp_paise,
            purchase_cost_paise,
            gst_rate_bps,
            target_margin_bps,
            minimum_margin_bps,
            is_active
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 1)
        """,
        (
            "TEST-001",
            "Test Product",
            category_id,
            unit_id,
            50000,
            0,
            1800,
            2000,
            0,
        ),
    )
    product_id = cursor.lastrowid

    connection.commit()
    connection.close()

    app = FastAPI()
    app.include_router(auth_router)
    app.include_router(purchase_router)

    with TestClient(app) as client:
        yield {
            "client": client,
            "supplier_id": supplier_id,
            "product_id": product_id,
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


def purchase_payload(data, invoice_number="INV-001"):
    return {
        "supplier_id": data["supplier_id"],
        "invoice_number": invoice_number,
        "invoice_date": "2026-12-28",
        "items": [
            {
                "product_id": data["product_id"],
                "quantity": 2,
                "purchase_unit_id": data["unit_id"],
                "stock_quantity": 2,
                "conversion_factor": 1,
                "unit_cost_paise": 10000,
                "gst_rate_bps": 1800,
                "input_gst_paise": 3600,
            }
        ],
    }


def create_purchase(data, role="admin"):
    client = data["client"]
    csrf = login(client, role)

    response = client.post(
        "/purchases/",
        json=purchase_payload(data),
        headers={"X-CSRF-Token": csrf},
    )

    assert response.status_code == 200
    return response.json()


def test_purchase_list_requires_authentication(purchase_client):
    client = purchase_client["client"]

    response = client.get("/purchases/")

    assert response.status_code == 401


def test_viewer_can_read_purchases(purchase_client):
    client = purchase_client["client"]
    login(client, "viewer")

    response = client.get("/purchases/")

    assert response.status_code == 200
    assert response.json()["total_purchases"] == 0


def test_viewer_cannot_create_purchase(purchase_client):
    client = purchase_client["client"]
    csrf = login(client, "viewer")

    response = client.post(
        "/purchases/",
        json=purchase_payload(purchase_client),
        headers={"X-CSRF-Token": csrf},
    )

    assert response.status_code == 403


def test_purchase_creation_requires_csrf(purchase_client):
    client = purchase_client["client"]
    login(client, "staff")

    response = client.post(
        "/purchases/",
        json=purchase_payload(purchase_client),
    )

    assert response.status_code == 403


def test_staff_can_create_purchase_and_update_stock_history(
    purchase_client,
):
    client = purchase_client["client"]

    result = create_purchase(purchase_client, role="staff")

    assert result["message"] == "Purchase created successfully"
    assert result["total_items"] == 1
    assert result["total_amount_paise"] == 23600

    connection = get_connection()

    purchase = connection.execute(
        "SELECT * FROM purchases WHERE id = ?",
        (result["purchase_id"],),
    ).fetchone()

    movement = connection.execute(
        """
        SELECT * FROM stock_movements
        WHERE reference_id = ?
          AND movement_type = 'PURCHASE'
        """,
        (result["purchase_id"],),
    ).fetchone()

    cost_history = connection.execute(
        """
        SELECT * FROM product_cost_history
        WHERE purchase_item_id = ?
        """,
        (
            connection.execute(
                "SELECT id FROM purchase_items WHERE purchase_id = ?",
                (result["purchase_id"],),
            ).fetchone()["id"],
        ),
    ).fetchone()

    product = connection.execute(
        "SELECT purchase_cost_paise FROM products WHERE id = ?",
        (purchase_client["product_id"],),
    ).fetchone()

    connection.close()

    assert purchase is not None
    assert movement is not None
    assert movement["quantity"] == 2
    assert cost_history is not None
    assert cost_history["purchase_cost_paise"] == 10000
    assert product["purchase_cost_paise"] == 10000


def test_duplicate_supplier_invoice_is_rejected(purchase_client):
    client = purchase_client["client"]

    create_purchase(purchase_client)

    csrf = login(client, "admin")

    response = client.post(
        "/purchases/",
        json=purchase_payload(
            purchase_client,
            invoice_number="inv-001",
        ),
        headers={"X-CSRF-Token": csrf},
    )

    assert response.status_code == 409


def test_manager_can_add_purchase_expenses(purchase_client):
    client = purchase_client["client"]

    purchase = create_purchase(purchase_client)

    csrf = login(client, "manager")

    response = client.post(
        f"/purchases/{purchase['purchase_id']}/expenses",
        json={
            "expenses": [
                {
                    "expense_type": "Transportation",
                    "description": "Purchase transport",
                    "amount_paise": 10000,
                    "recoverable_gst_paise": 1800,
                }
            ]
        },
        headers={"X-CSRF-Token": csrf},
    )

    assert response.status_code == 200

    result = response.json()

    assert result["total_expenses_paise"] == 10000
    assert result["recoverable_gst_paise"] == 1800
    assert result["allocated_expense_paise"] == 8200

    assert (
        result["updated_items"][0]["allocated_expense_per_unit_paise"]
        == 4100
    )
    assert (
        result["updated_items"][0]["landed_cost_per_unit_paise"]
        == 14100
    )


def test_staff_cannot_add_purchase_expenses(purchase_client):
    client = purchase_client["client"]

    purchase = create_purchase(purchase_client)

    csrf = login(client, "staff")

    response = client.post(
        f"/purchases/{purchase['purchase_id']}/expenses",
        json={
            "expenses": [
                {
                    "expense_type": "Transportation",
                    "amount_paise": 10000,
                    "recoverable_gst_paise": 0,
                }
            ]
        },
        headers={"X-CSRF-Token": csrf},
    )

    assert response.status_code == 403

def test_purchase_creation_does_not_expose_internal_errors(
    purchase_client,
):
    client = purchase_client["client"]
    csrf = login(client, "admin")

    connection = get_connection()
    connection.execute("""
        CREATE TRIGGER test_purchase_error
        BEFORE INSERT ON purchases
        BEGIN
            SELECT RAISE(ABORT, 'SENSITIVE_DB_DETAIL');
        END;
    """)
    connection.commit()
    connection.close()

    response = client.post(
        "/purchases/",
        json=purchase_payload(purchase_client),
        headers={"X-CSRF-Token": csrf},
    )

    assert response.status_code == 500
    assert "SENSITIVE_DB_DETAIL" not in response.text
    assert response.json()["detail"] == (
        "An unexpected error occurred while creating the purchase."
    )

    connection = get_connection()
    count = connection.execute(
        "SELECT COUNT(*) AS total FROM purchases"
    ).fetchone()["total"]
    connection.close()

    assert count == 0


def test_expense_allocation_does_not_expose_internal_errors(
    purchase_client,
):
    client = purchase_client["client"]

    purchase = create_purchase(purchase_client)
    csrf = login(client, "admin")

    connection = get_connection()
    connection.execute("""
        CREATE TRIGGER test_expense_error
        BEFORE INSERT ON purchase_expenses
        BEGIN
            SELECT RAISE(ABORT, 'SENSITIVE_DB_DETAIL');
        END;
    """)
    connection.commit()
    connection.close()

    response = client.post(
        f"/purchases/{purchase['purchase_id']}/expenses",
        json={
            "expenses": [
                {
                    "expense_type": "Transportation",
                    "amount_paise": 10000,
                    "recoverable_gst_paise": 0,
                }
            ]
        },
        headers={"X-CSRF-Token": csrf},
    )

    assert response.status_code == 500
    assert "SENSITIVE_DB_DETAIL" not in response.text
    assert response.json()["detail"] == (
        "An unexpected error occurred while allocating purchase expenses."
    )

    connection = get_connection()
    count = connection.execute(
        "SELECT COUNT(*) AS total FROM purchase_expenses WHERE purchase_id = ?",
        (purchase["purchase_id"],),
    ).fetchone()["total"]
    connection.close()

    assert count == 0
@pytest.mark.parametrize("role", ["admin", "manager"])
def test_admin_and_manager_can_create_purchase(purchase_client, role):
    result = create_purchase(purchase_client, role=role)

    assert result["message"] == "Purchase created successfully"


def test_admin_can_add_purchase_expenses(purchase_client):
    client = purchase_client["client"]
    purchase = create_purchase(purchase_client, role="admin")
    csrf = login(client, "admin")

    response = client.post(
        f"/purchases/{purchase['purchase_id']}/expenses",
        json={
            "expenses": [
                {
                    "expense_type": "Transportation",
                    "amount_paise": 10000,
                    "recoverable_gst_paise": 0,
                }
            ]
        },
        headers={"X-CSRF-Token": csrf},
    )

    assert response.status_code == 200


def test_viewer_cannot_add_purchase_expenses(purchase_client):
    client = purchase_client["client"]
    purchase = create_purchase(purchase_client)
    csrf = login(client, "viewer")

    response = client.post(
        f"/purchases/{purchase['purchase_id']}/expenses",
        json={
            "expenses": [
                {
                    "expense_type": "Transportation",
                    "amount_paise": 10000,
                    "recoverable_gst_paise": 0,
                }
            ]
        },
        headers={"X-CSRF-Token": csrf},
    )

    assert response.status_code == 403


def test_purchase_expenses_require_csrf(purchase_client):
    client = purchase_client["client"]
    purchase = create_purchase(purchase_client)
    login(client, "manager")

    response = client.post(
        f"/purchases/{purchase['purchase_id']}/expenses",
        json={
            "expenses": [
                {
                    "expense_type": "Transportation",
                    "amount_paise": 10000,
                    "recoverable_gst_paise": 0,
                }
            ]
        },
    )

    assert response.status_code == 403


@pytest.mark.parametrize(
    "field",
    ["quantity", "stock_quantity", "conversion_factor"],
)
@pytest.mark.parametrize(
    "value",
    [float("nan"), float("inf"), float("-inf")],
    ids=["nan", "positive-infinity", "negative-infinity"],
)
def test_purchase_item_rejects_non_finite_values(field, value):
    payload = {
        "product_id": 1,
        "quantity": 2,
        "purchase_unit_id": 1,
        "stock_quantity": 2,
        "conversion_factor": 1,
        "unit_cost_paise": 10000,
        "gst_rate_bps": 1800,
        "input_gst_paise": 3600,
    }

    with pytest.raises(ValidationError):
        PurchaseItemCreate(**(payload | {field: value}))