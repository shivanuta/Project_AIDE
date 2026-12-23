
import sqlite3

import pytest

from app.ai.agents.inventory_agent import InventoryAgent


# --------------------------------------------------
# Connection tracking
# --------------------------------------------------

class TrackingConnection(sqlite3.Connection):
    """SQLite connection that tracks close calls."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.close_calls = 0

    def close(self):
        self.close_calls += 1
        super().close()


# --------------------------------------------------
# Test database fixture
# --------------------------------------------------

@pytest.fixture
def inventory_agent():
    """Create an isolated in-memory inventory database."""

    connection = sqlite3.connect(
        ":memory:",
        factory=TrackingConnection,
    )
    connection.row_factory = sqlite3.Row

    connection.execute("""
        CREATE TABLE units (
            id INTEGER PRIMARY KEY,
            name TEXT NOT NULL,
            abbreviation TEXT NOT NULL
        )
    """)

    connection.execute("""
        CREATE TABLE products (
            id INTEGER PRIMARY KEY,
            sku TEXT,
            name TEXT NOT NULL,
            stock_unit_id INTEGER,
            purchase_cost_paise INTEGER NOT NULL DEFAULT 0,
            is_active INTEGER DEFAULT 1
        )
    """)

    connection.execute("""
        CREATE TABLE stock_movements (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            product_id INTEGER NOT NULL,
            movement_type TEXT NOT NULL,
            quantity REAL NOT NULL,
            reference_type TEXT,
            reference_id INTEGER,
            reason TEXT,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        )
    """)

    # Insert unit
    connection.execute("""
        INSERT INTO units (id, name, abbreviation)
        VALUES (1, 'Piece', 'PCS')
    """)

    # Insert products
    connection.executemany("""
        INSERT INTO products (
            id,
            sku,
            name,
            stock_unit_id,
            purchase_cost_paise,
            is_active
        )
        VALUES (?, ?, ?, ?, ?, ?)
    """, [
        (1, "SKU001", "Metal Box", 1, 2500, 1),
        (2, "SKU002", "Electrical Wire", 1, 1000, 1),
        (3, "SKU003", "Inactive Product", 1, 1500, 0),
    ])

    # Insert stock movements for Metal Box
    connection.executemany("""
        INSERT INTO stock_movements (
            product_id,
            movement_type,
            quantity
        )
        VALUES (?, ?, ?)
    """, [
        (1, "PURCHASE", 100),
        (1, "SALE", 20),
        (1, "ADJUSTMENT_IN", 5),
        (1, "ADJUSTMENT_OUT", 3),
        (1, "DAMAGE", 2),
    ])

    connection.commit()

    agent = InventoryAgent(
        connection_factory=lambda: connection
    )

    yield agent

    # Close only if the agent has not already closed it.
    if connection.close_calls == 0:
        connection.close()


# --------------------------------------------------
# Agent initialization tests
# --------------------------------------------------

def test_inventory_agent_initialization(inventory_agent):
    assert inventory_agent.agent_id == "inventory_agent"
    assert inventory_agent.name == "Inventory Agent"
    assert inventory_agent.department == "Inventory"


# --------------------------------------------------
# Inventory retrieval tests
# --------------------------------------------------

def test_get_inventory_returns_active_products(inventory_agent):
    result = inventory_agent.get_inventory()

    assert result["total_products"] == 2
    assert len(result["inventory"]) == 2
    assert result["negative_stock_products"] == 0

    product_names = [
        item["product_name"]
        for item in result["inventory"]
    ]

    assert "Metal Box" in product_names
    assert "Electrical Wire" in product_names
    assert "Inactive Product" not in product_names


def test_get_inventory_calculates_available_stock(inventory_agent):
    result = inventory_agent.get_inventory()

    metal_box = next(
        item for item in result["inventory"]
        if item["product_id"] == 1
    )

    # 100 - 20 + 5 - 3 - 2 = 80
    assert metal_box["available_stock"] == 80
    assert metal_box["is_negative_stock"] == 0


def test_get_inventory_calculates_stock_value(inventory_agent):
    result = inventory_agent.get_inventory()

    metal_box = next(
        item for item in result["inventory"]
        if item["product_id"] == 1
    )

    # 80 pieces * 2500 paise = 200000 paise
    assert metal_box["stock_value_paise"] == 200000


def test_get_inventory_handles_product_without_movements(inventory_agent):
    result = inventory_agent.get_inventory()

    wire = next(
        item for item in result["inventory"]
        if item["product_id"] == 2
    )

    assert wire["available_stock"] == 0
    assert wire["stock_value_paise"] == 0
    assert wire["is_negative_stock"] == 0


def test_get_inventory_flags_negative_stock(inventory_agent):
    connection = inventory_agent.connection_factory()

    connection.execute("""
        INSERT INTO stock_movements (
            product_id,
            movement_type,
            quantity
        )
        VALUES (?, ?, ?)
    """, (2, "SALE", 10))

    connection.commit()

    result = inventory_agent.get_inventory()

    wire = next(
        item for item in result["inventory"]
        if item["product_id"] == 2
    )

    assert wire["available_stock"] == -10
    assert wire["is_negative_stock"] == 1
    assert result["negative_stock_products"] == 1


def test_get_inventory_rejects_unknown_movement_type(inventory_agent):
    connection = inventory_agent.connection_factory()

    connection.execute("""
        INSERT INTO stock_movements (
            product_id,
            movement_type,
            quantity
        )
        VALUES (?, ?, ?)
    """, (1, "UNKNOWN_MOVEMENT", 10))

    connection.commit()

    with pytest.raises(
        RuntimeError,
        match="Unsupported stock movement type",
    ):
        inventory_agent.get_inventory()


# --------------------------------------------------
# Stock movement history tests
# --------------------------------------------------

def test_get_stock_movements_returns_history(inventory_agent):
    result = inventory_agent.get_stock_movements(1)

    assert result["product_id"] == 1
    assert result["product_name"] == "Metal Box"
    assert result["total_movements"] == 5
    assert len(result["movements"]) == 5

    # Latest movement first
    assert result["movements"][0]["movement_type"] == "DAMAGE"


def test_get_stock_movements_rejects_missing_product(inventory_agent):
    with pytest.raises(
        ValueError,
        match="Product not found",
    ):
        inventory_agent.get_stock_movements(999)


def test_get_stock_movements_closes_connection_on_missing_product(
    inventory_agent,
):
    connection = inventory_agent.connection_factory()

    with pytest.raises(
        ValueError,
        match="Product not found",
    ):
        inventory_agent.get_stock_movements(999)

    assert connection.close_calls == 1


# --------------------------------------------------
# Input validation tests
# --------------------------------------------------

@pytest.mark.parametrize("product_id", [
    0,
    -1,
    True,
    "1",
    None,
])
def test_process_rejects_invalid_product_id(
    inventory_agent,
    product_id,
):
    with pytest.raises(ValueError):
        inventory_agent.process({
            "operation": "get_stock_movements",
            "product_id": product_id,
        })


def test_process_rejects_unsupported_operation(inventory_agent):
    with pytest.raises(
        ValueError,
        match="Unsupported inventory operation",
    ):
        inventory_agent.process({
            "operation": "delete_inventory"
        })


def test_process_rejects_non_dictionary_task(inventory_agent):
    with pytest.raises(
        ValueError,
        match="Task must be a dictionary",
    ):
        inventory_agent.process("invalid task")


# --------------------------------------------------
# Connection cleanup tests
# --------------------------------------------------

def test_get_inventory_closes_connection(inventory_agent):
    connection = inventory_agent.connection_factory()

    inventory_agent.get_inventory()

    assert connection.close_calls == 1


def test_get_inventory_closes_connection_on_unknown_movement(
    inventory_agent,
):
    connection = inventory_agent.connection_factory()

    connection.execute("""
        INSERT INTO stock_movements (
            product_id,
            movement_type,
            quantity
        )
        VALUES (?, ?, ?)
    """, (1, "UNKNOWN_MOVEMENT", 10))

    connection.commit()

    with pytest.raises(
        RuntimeError,
        match="Unsupported stock movement type",
    ):
        inventory_agent.get_inventory()

    assert connection.close_calls == 1


def test_get_inventory_closes_connection_on_database_error(
    inventory_agent,
):
    connection = inventory_agent.connection_factory()

    connection.execute("DROP TABLE stock_movements")
    connection.commit()

    with pytest.raises(sqlite3.OperationalError):
        inventory_agent.get_inventory()

    assert connection.close_calls == 1
def test_get_stock_movements_closes_connection(
    inventory_agent,
):
    connection = inventory_agent.connection_factory()

    inventory_agent.get_stock_movements(1)

    assert connection.close_calls == 1