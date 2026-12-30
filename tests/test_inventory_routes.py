import pytest

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.database import get_connection, initialize_database
from app.auth.models import initialize_auth_tables
from app.auth.routes import router as auth_router
from app.auth.service import create_user
from app.inventory_routes import router as inventory_router


PASSWORD = "TestPassword@12345"


@pytest.fixture
def inventory_client(tmp_path, monkeypatch):
    db_path = tmp_path / "test_inventory_routes.db"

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
            "INV-TEST-001",
            "Inventory Test Product",
            category_id,
            unit_id,
            50000,
            10000,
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
    app.include_router(inventory_router)

    with TestClient(app) as client:
        yield {
            "client": client,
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


def add_stock_movement(product_id, quantity, movement_type="PURCHASE"):
    connection = get_connection()
    connection.execute(
        """
        INSERT INTO stock_movements (
            product_id,
            movement_type,
            quantity,
            reference_type,
            reference_id,
            reason
        )
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (
            product_id,
            movement_type,
            quantity,
            "TEST",
            None,
            "Test stock seed",
        ),
    )
    connection.commit()
    connection.close()


def adjustment_payload(
    product_id,
    movement_type="ADJUSTMENT_IN",
    quantity=5,
    reason="Physical stock count",
):
    return {
        "product_id": product_id,
        "movement_type": movement_type,
        "quantity": quantity,
        "reason": reason,
    }


# --------------------------------------------------
# Authentication and RBAC Tests
# --------------------------------------------------

def test_inventory_summary_requires_authentication(inventory_client):
    client = inventory_client["client"]

    response = client.get("/inventory/")

    assert response.status_code == 401


def test_viewer_can_read_inventory_summary(inventory_client):
    client = inventory_client["client"]
    login(client, "viewer")

    response = client.get("/inventory/")

    assert response.status_code == 200
    result = response.json()

    assert result["total_products"] == 1
    assert result["inventory"][0]["product_id"] == inventory_client["product_id"]
    assert result["inventory"][0]["available_stock"] == 0


def test_stock_movements_require_authentication(inventory_client):
    client = inventory_client["client"]

    response = client.get(
        f"/inventory/{inventory_client['product_id']}/movements"
    )

    assert response.status_code == 401


def test_viewer_can_read_stock_movements(inventory_client):
    client = inventory_client["client"]
    product_id = inventory_client["product_id"]
    add_stock_movement(product_id, 7)

    login(client, "viewer")

    response = client.get(f"/inventory/{product_id}/movements")

    assert response.status_code == 200
    result = response.json()

    assert result["product_id"] == product_id
    assert result["total_movements"] == 1
    assert result["movements"][0]["quantity"] == 7


def test_viewer_cannot_adjust_stock(inventory_client):
    client = inventory_client["client"]
    product_id = inventory_client["product_id"]
    csrf = login(client, "viewer")

    response = client.post(
        "/inventory/adjustments",
        json=adjustment_payload(product_id),
        headers={"X-CSRF-Token": csrf},
    )

    assert response.status_code == 403


def test_stock_adjustment_requires_csrf(inventory_client):
    client = inventory_client["client"]
    login(client, "admin")

    response = client.post(
        "/inventory/adjustments",
        json=adjustment_payload(inventory_client["product_id"]),
    )

    assert response.status_code == 403


def test_inventory_adjustment_requires_authentication(inventory_client):
    client = inventory_client["client"]

    response = client.post(
        "/inventory/adjustments",
        json=adjustment_payload(
            inventory_client["product_id"]
        ),
    )

    assert response.status_code == 401


@pytest.mark.parametrize("role", ["manager", "staff"])
def test_manager_and_staff_can_adjust_stock(
    inventory_client,
    role,
):
    client = inventory_client["client"]
    product_id = inventory_client["product_id"]
    csrf = login(client, role)

    response = client.post(
        "/inventory/adjustments",
        json=adjustment_payload(product_id),
        headers={"X-CSRF-Token": csrf},
    )

    assert response.status_code == 200
    assert response.json()["available_stock"] == 5


@pytest.mark.parametrize(
    "role",
    ["admin", "manager", "staff", "viewer"],
)
def test_all_roles_can_read_inventory_and_movements(
    inventory_client,
    role,
):
    client = inventory_client["client"]
    product_id = inventory_client["product_id"]

    add_stock_movement(product_id, 7)
    login(client, role)

    inventory_response = client.get("/inventory/")
    movements_response = client.get(
        f"/inventory/{product_id}/movements"
    )

    assert inventory_response.status_code == 200
    assert movements_response.status_code == 200
    assert movements_response.json()["total_movements"] == 1


# --------------------------------------------------
# Stock Adjustment Tests
# --------------------------------------------------

def test_admin_can_adjust_stock_in_and_update_inventory(inventory_client):
    client = inventory_client["client"]
    product_id = inventory_client["product_id"]
    csrf = login(client, "admin")

    response = client.post(
        "/inventory/adjustments",
        json=adjustment_payload(product_id, quantity=5),
        headers={"X-CSRF-Token": csrf},
    )

    assert response.status_code == 200
    result = response.json()

    assert result["message"] == "Stock adjusted successfully"
    assert result["movement_type"] == "ADJUSTMENT_IN"
    assert result["previous_stock"] == 0
    assert result["available_stock"] == 5

    summary = client.get("/inventory/")
    assert summary.status_code == 200
    assert summary.json()["inventory"][0]["available_stock"] == 5

    movements = client.get(f"/inventory/{product_id}/movements")
    assert movements.status_code == 200
    assert movements.json()["total_movements"] == 1


def test_admin_can_adjust_stock_out_when_stock_is_available(inventory_client):
    client = inventory_client["client"]
    product_id = inventory_client["product_id"]
    add_stock_movement(product_id, 10)
    csrf = login(client, "admin")

    response = client.post(
        "/inventory/adjustments",
        json=adjustment_payload(
            product_id,
            movement_type="ADJUSTMENT_OUT",
            quantity=4,
            reason="Damaged stock removal",
        ),
        headers={"X-CSRF-Token": csrf},
    )

    assert response.status_code == 200
    result = response.json()

    assert result["previous_stock"] == 10
    assert result["available_stock"] == 6


def test_stock_adjustment_rejects_quantity_above_available_stock(inventory_client):
    client = inventory_client["client"]
    product_id = inventory_client["product_id"]
    add_stock_movement(product_id, 3)
    csrf = login(client, "admin")

    response = client.post(
        "/inventory/adjustments",
        json=adjustment_payload(
            product_id,
            movement_type="ADJUSTMENT_OUT",
            quantity=4,
        ),
        headers={"X-CSRF-Token": csrf},
    )

    assert response.status_code == 400
    assert "Insufficient stock" in response.json()["detail"]

    connection = get_connection()
    count = connection.execute(
        "SELECT COUNT(*) AS total FROM stock_movements WHERE product_id = ?",
        (product_id,),
    ).fetchone()["total"]
    connection.close()

    assert count == 1


def test_stock_adjustment_allows_exact_available_stock(inventory_client):
    client = inventory_client["client"]
    product_id = inventory_client["product_id"]
    add_stock_movement(product_id, 5)
    csrf = login(client, "admin")

    response = client.post(
        "/inventory/adjustments",
        json=adjustment_payload(
            product_id,
            movement_type="ADJUSTMENT_OUT",
            quantity=5,
        ),
        headers={"X-CSRF-Token": csrf},
    )

    assert response.status_code == 200
    assert response.json()["available_stock"] == 0


@pytest.mark.parametrize("quantity", [0.5, 1.25])
def test_stock_adjustment_accepts_fractional_quantities(
    inventory_client,
    quantity,
):
    client = inventory_client["client"]
    product_id = inventory_client["product_id"]
    csrf = login(client, "admin")

    response = client.post(
        "/inventory/adjustments",
        json=adjustment_payload(
            product_id,
            quantity=quantity,
        ),
        headers={"X-CSRF-Token": csrf},
    )

    assert response.status_code == 200
    assert response.json()["available_stock"] == pytest.approx(quantity)


# --------------------------------------------------
# Quantity and Input Validation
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
def test_stock_adjustment_rejects_invalid_quantities(
    inventory_client,
    quantity,
):
    client = inventory_client["client"]
    csrf = login(client, "admin")

    response = client.post(
        "/inventory/adjustments",
        json=adjustment_payload(
            inventory_client["product_id"],
            quantity=quantity,
        ),
        headers={"X-CSRF-Token": csrf},
    )

    assert response.status_code == 422


def test_stock_adjustment_rejects_invalid_movement_type(inventory_client):
    client = inventory_client["client"]
    csrf = login(client, "admin")

    response = client.post(
        "/inventory/adjustments",
        json=adjustment_payload(
            inventory_client["product_id"],
            movement_type="PURCHASE",
        ),
        headers={"X-CSRF-Token": csrf},
    )

    assert response.status_code == 422


def test_stock_adjustment_rejects_whitespace_only_reason(inventory_client):
    client = inventory_client["client"]
    csrf = login(client, "admin")

    response = client.post(
        "/inventory/adjustments",
        json=adjustment_payload(
            inventory_client["product_id"],
            reason="   ",
        ),
        headers={"X-CSRF-Token": csrf},
    )

    assert response.status_code == 422


def test_stock_adjustment_rejects_reason_too_short_after_trimming(
    inventory_client,
):
    client = inventory_client["client"]
    csrf = login(client, "admin")

    response = client.post(
        "/inventory/adjustments",
        json=adjustment_payload(
            inventory_client["product_id"],
            reason="  a  ",
        ),
        headers={"X-CSRF-Token": csrf},
    )

    assert response.status_code == 422


# --------------------------------------------------
# Product Validation
# --------------------------------------------------

def test_stock_adjustment_rejects_nonexistent_product(inventory_client):
    client = inventory_client["client"]
    csrf = login(client, "admin")

    response = client.post(
        "/inventory/adjustments",
        json=adjustment_payload(999999),
        headers={"X-CSRF-Token": csrf},
    )

    assert response.status_code == 404
    assert response.json()["detail"] == "Active product not found"


def test_stock_adjustment_rejects_inactive_product(inventory_client):
    client = inventory_client["client"]
    product_id = inventory_client["product_id"]

    connection = get_connection()
    connection.execute(
        "UPDATE products SET is_active = 0 WHERE id = ?",
        (product_id,),
    )
    connection.commit()
    connection.close()

    csrf = login(client, "admin")

    response = client.post(
        "/inventory/adjustments",
        json=adjustment_payload(product_id),
        headers={"X-CSRF-Token": csrf},
    )

    assert response.status_code == 404
    assert response.json()["detail"] == "Active product not found"


def test_stock_movements_return_404_for_nonexistent_product(inventory_client):
    client = inventory_client["client"]
    login(client, "viewer")

    response = client.get("/inventory/999999/movements")

    assert response.status_code == 404
    assert response.json()["detail"] == "Product not found"


def test_inventory_summary_excludes_inactive_products(inventory_client):
    client = inventory_client["client"]
    product_id = inventory_client["product_id"]

    connection = get_connection()
    connection.execute(
        "UPDATE products SET is_active = 0 WHERE id = ?",
        (product_id,),
    )
    connection.commit()
    connection.close()

    login(client, "admin")

    response = client.get("/inventory/")

    assert response.status_code == 200
    assert response.json()["total_products"] == 0
    assert response.json()["inventory"] == []


# --------------------------------------------------
# Error Handling and Transaction Safety
# --------------------------------------------------

def test_stock_adjustment_does_not_expose_internal_errors(inventory_client):
    client = inventory_client["client"]
    product_id = inventory_client["product_id"]
    csrf = login(client, "admin")

    connection = get_connection()
    connection.execute(
        """
        CREATE TRIGGER test_inventory_adjustment_error
        BEFORE INSERT ON stock_movements
        BEGIN
            SELECT RAISE(ABORT, 'SENSITIVE_INVENTORY_DB_DETAIL');
        END;
        """
    )
    connection.commit()
    connection.close()

    response = client.post(
        "/inventory/adjustments",
        json=adjustment_payload(product_id),
        headers={"X-CSRF-Token": csrf},
    )

    assert response.status_code == 500
    assert "SENSITIVE_INVENTORY_DB_DETAIL" not in response.text
    assert response.json()["detail"] == (
        "An unexpected error occurred while adjusting stock."
    )

    connection = get_connection()
    count = connection.execute(
        "SELECT COUNT(*) AS total FROM stock_movements WHERE product_id = ?",
        (product_id,),
    ).fetchone()["total"]
    connection.close()

    assert count == 0