
import sqlite3

import pytest

from app.ai.agents.purchase_agent import PurchaseAgent


# --------------------------------------------------
# CONNECTION TRACKING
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
# TEST DATABASE FIXTURE
# --------------------------------------------------

@pytest.fixture
def purchase_agent():
    """Create an isolated in-memory purchase database."""

    connection = sqlite3.connect(
        ":memory:",
        factory=TrackingConnection,
    )

    connection.row_factory = sqlite3.Row

    # Suppliers
    connection.execute("""
        CREATE TABLE suppliers (
            id INTEGER PRIMARY KEY,
            name TEXT NOT NULL,
            phone TEXT,
            gstin TEXT,
            address TEXT,
            email TEXT,
            is_active INTEGER NOT NULL DEFAULT 1
        )
    """)

    # Purchases
    connection.execute("""
        CREATE TABLE purchases (
            id INTEGER PRIMARY KEY,
            supplier_id INTEGER NOT NULL,
            invoice_number TEXT,
            invoice_date TEXT,
            total_amount_paise INTEGER DEFAULT 0,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (supplier_id)
                REFERENCES suppliers(id)
        )
    """)

    # Units
    connection.execute("""
        CREATE TABLE units (
            id INTEGER PRIMARY KEY,
            name TEXT NOT NULL,
            abbreviation TEXT
        )
    """)

    # Products
    connection.execute("""
        CREATE TABLE products (
            id INTEGER PRIMARY KEY,
            sku TEXT,
            name TEXT NOT NULL,
            purchase_cost_paise INTEGER DEFAULT 0
        )
    """)

    # Purchase items
    connection.execute("""
        CREATE TABLE purchase_items (
            id INTEGER PRIMARY KEY,
            purchase_id INTEGER NOT NULL,
            product_id INTEGER NOT NULL,
            quantity REAL NOT NULL,
            purchase_unit_id INTEGER NOT NULL,
            stock_quantity REAL NOT NULL,
            conversion_factor REAL NOT NULL,
            unit_cost_paise INTEGER NOT NULL,
            gst_rate_bps INTEGER NOT NULL,
            input_gst_paise INTEGER NOT NULL DEFAULT 0,

            FOREIGN KEY (purchase_id)
                REFERENCES purchases(id),

            FOREIGN KEY (product_id)
                REFERENCES products(id),

            FOREIGN KEY (purchase_unit_id)
                REFERENCES units(id)
        )
    """)

    # Purchase expenses
    connection.execute("""
        CREATE TABLE purchase_expenses (
            id INTEGER PRIMARY KEY,
            purchase_id INTEGER NOT NULL,
            expense_type TEXT NOT NULL,
            description TEXT,
            amount_paise INTEGER NOT NULL,
            recoverable_gst_paise INTEGER DEFAULT 0,

            FOREIGN KEY (purchase_id)
                REFERENCES purchases(id)
        )
    """)

    # Expense allocations
    connection.execute("""
        CREATE TABLE expense_allocations (
            id INTEGER PRIMARY KEY,
            expense_id INTEGER NOT NULL,
            purchase_item_id INTEGER NOT NULL,
            allocated_amount_paise INTEGER NOT NULL,

            FOREIGN KEY (expense_id)
                REFERENCES purchase_expenses(id),

            FOREIGN KEY (purchase_item_id)
                REFERENCES purchase_items(id)
        )
    """)

    # Product cost history
    connection.execute("""
        CREATE TABLE product_cost_history (
            id INTEGER PRIMARY KEY,
            product_id INTEGER NOT NULL,
            purchase_item_id INTEGER,
            purchase_cost_paise INTEGER NOT NULL,
            allocated_expense_paise INTEGER NOT NULL,
            landed_cost_paise INTEGER NOT NULL,
            recorded_at TEXT DEFAULT CURRENT_TIMESTAMP,

            FOREIGN KEY (product_id)
                REFERENCES products(id),

            FOREIGN KEY (purchase_item_id)
                REFERENCES purchase_items(id)
        )
    """)

    # Suppliers
    connection.executemany("""
        INSERT INTO suppliers (
            id,
            name,
            phone,
            gstin,
            address,
            email,
            is_active
        )
        VALUES (?, ?, ?, ?, ?, ?, ?)
    """, [
        (
            1,
            "ABC Electricals",
            "9876543210",
            "GSTIN-ABC",
            "Hyderabad",
            "abc@example.com",
            1,
        ),
        (
            2,
            "XYZ Suppliers",
            "9876543211",
            "GSTIN-XYZ",
            "Secunderabad",
            "xyz@example.com",
            1,
        ),
        (
            3,
            "Inactive Supplier",
            "9876543212",
            "GSTIN-123",
            "Hyderabad",
            "inactive@example.com",
            0,
        ),
    ])

    # Purchases
    connection.executemany("""
        INSERT INTO purchases (
            id,
            supplier_id,
            invoice_number,
            invoice_date,
            total_amount_paise,
            created_at
        )
        VALUES (?, ?, ?, ?, ?, ?)
    """, [
        (
            1, 1, "INV-001",
            "2026-12-20", 2500000,
            "2026-12-20 10:30:00",
        ),
        (
            2, 2, "INV-002",
            "2026-12-21", 1500000,
            "2026-12-21 11:30:00",
        ),
        (
            3, 1, "INV-003",
            "2026-12-22", 3500000,
            "2026-12-22 12:30:00",
        ),
    ])

    # Units
    connection.execute("""
        INSERT INTO units (id, name, abbreviation)
        VALUES (1, 'Piece', 'PCS')
    """)

    # Products
    connection.executemany("""
        INSERT INTO products (
            id,
            sku,
            name,
            purchase_cost_paise
        )
        VALUES (?, ?, ?, ?)
    """, [
        (1, "BOX-001", "Metal Box", 12500),
        (2, "WIRE-001", "Electrical Wire", 25000),
    ])

    # Purchase items
    connection.executemany("""
        INSERT INTO purchase_items (
            id,
            purchase_id,
            product_id,
            quantity,
            purchase_unit_id,
            stock_quantity,
            conversion_factor,
            unit_cost_paise,
            gst_rate_bps,
            input_gst_paise
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, [
        (
            1, 1, 1, 10, 1,
            10, 1, 10000, 1800, 18000,
        ),
        (
            2, 1, 2, 5, 1,
            5, 1, 20000, 1800, 18000,
        ),
        (
            3, 3, 1, 20, 1,
            20, 1, 11000, 1800, 39600,
        ),
    ])

    # Purchase expenses
    connection.execute("""
        INSERT INTO purchase_expenses (
            id,
            purchase_id,
            expense_type,
            description,
            amount_paise,
            recoverable_gst_paise
        )
        VALUES (
            1, 1, 'TRANSPORT',
            'Transportation charges',
            100000, 18000
        )
    """)

    # Expense allocations
    connection.executemany("""
        INSERT INTO expense_allocations (
            id,
            expense_id,
            purchase_item_id,
            allocated_amount_paise
        )
        VALUES (?, ?, ?, ?)
    """, [
        (1, 1, 1, 50000),
        (2, 1, 2, 32000),
    ])

    # Product cost history
    connection.executemany("""
        INSERT INTO product_cost_history (
            id,
            product_id,
            purchase_item_id,
            purchase_cost_paise,
            allocated_expense_paise,
            landed_cost_paise,
            recorded_at
        )
        VALUES (?, ?, ?, ?, ?, ?, ?)
    """, [
        (
            1, 1, 1, 10000, 5000,
            15000, "2026-12-20 10:30:00",
        ),
        (
            2, 2, 2, 20000, 6400,
            26400, "2026-12-20 10:30:00",
        ),
        (
            3, 1, 3, 11000, 0,
            11000, "2026-12-22 12:30:00",
        ),
    ])

    connection.commit()

    agent = PurchaseAgent(
        connection_factory=lambda: connection
    )

    yield agent

    if connection.close_calls == 0:
        connection.close()


# --------------------------------------------------
# AGENT INITIALIZATION TESTS
# --------------------------------------------------

def test_purchase_agent_initialization(purchase_agent):

    assert purchase_agent.agent_id == "purchase_agent"
    assert purchase_agent.name == "Purchase Agent"
    assert purchase_agent.department == "Purchase"

    expected_capabilities = {
        "get_purchases",
        "get_purchase_details",
        "get_supplier_purchases",
        "get_purchase_expenses",
        "get_purchase_cost_history",
        "get_supplier_summary",
    }

    assert set(purchase_agent.capabilities) == expected_capabilities


# --------------------------------------------------
# PURCHASE RETRIEVAL TESTS
# --------------------------------------------------

def test_get_purchases_returns_all_records(purchase_agent):

    result = purchase_agent.get_purchases()

    assert result["total_purchases"] == 3
    assert result["returned_purchases"] == 3
    assert len(result["purchases"]) == 3


def test_get_purchases_returns_supplier_names(purchase_agent):

    result = purchase_agent.get_purchases()

    assert result["purchases"][0]["supplier_name"] == "ABC Electricals"
    assert result["purchases"][1]["supplier_name"] == "XYZ Suppliers"


def test_get_purchases_returns_latest_first(purchase_agent):

    result = purchase_agent.get_purchases()

    assert [
        row["purchase_id"]
        for row in result["purchases"]
    ] == [3, 2, 1]


def test_get_purchases_returns_financial_values(purchase_agent):

    result = purchase_agent.get_purchases()

    purchase = result["purchases"][0]

    assert purchase["invoice_number"] == "INV-003"
    assert purchase["total_amount_paise"] == 3500000


def test_get_purchases_respects_limit(purchase_agent):

    result = purchase_agent.get_purchases(limit=2)

    assert result["total_purchases"] == 3
    assert result["returned_purchases"] == 2


def test_get_purchases_respects_offset(purchase_agent):

    result = purchase_agent.get_purchases(
        limit=2,
        offset=1,
    )

    assert result["returned_purchases"] == 2
    assert result["purchases"][0]["purchase_id"] == 2


def test_get_purchases_returns_empty_page(purchase_agent):

    result = purchase_agent.get_purchases(
        limit=50,
        offset=10,
    )

    assert result["total_purchases"] == 3
    assert result["returned_purchases"] == 0
    assert result["purchases"] == []


# --------------------------------------------------
# PURCHASE DETAILS TESTS
# --------------------------------------------------

def test_get_purchase_details_returns_invoice(purchase_agent):

    result = purchase_agent.get_purchase_details(1)

    assert result["purchase"]["purchase_id"] == 1
    assert result["purchase"]["supplier_name"] == "ABC Electricals"
    assert result["purchase"]["invoice_number"] == "INV-001"


def test_get_purchase_details_returns_items(purchase_agent):

    result = purchase_agent.get_purchase_details(1)

    assert result["total_items"] == 2
    assert result["items"][0]["product_name"] == "Metal Box"
    assert result["items"][1]["product_name"] == "Electrical Wire"


def test_get_purchase_details_returns_unit_information(purchase_agent):

    result = purchase_agent.get_purchase_details(1)

    item = result["items"][0]

    assert item["purchase_unit"] == "Piece"
    assert item["purchase_unit_abbreviation"] == "PCS"


def test_get_purchase_details_rejects_missing_purchase(purchase_agent):

    with pytest.raises(ValueError, match="was not found"):
        purchase_agent.get_purchase_details(999)


# --------------------------------------------------
# SUPPLIER PURCHASE TESTS
# --------------------------------------------------

def test_get_supplier_purchases_returns_supplier(purchase_agent):

    result = purchase_agent.get_supplier_purchases(1)

    assert result["supplier"]["name"] == "ABC Electricals"


def test_get_supplier_purchases_returns_only_matching_records(
    purchase_agent,
):

    result = purchase_agent.get_supplier_purchases(1)

    assert result["total_purchases"] == 2

    assert [
        row["invoice_number"]
        for row in result["purchases"]
    ] == ["INV-003", "INV-001"]


def test_get_supplier_purchases_respects_pagination(purchase_agent):

    result = purchase_agent.get_supplier_purchases(
        supplier_id=1,
        limit=1,
        offset=1,
    )

    assert result["returned_purchases"] == 1
    assert result["purchases"][0]["invoice_number"] == "INV-001"


def test_get_supplier_purchases_rejects_missing_supplier(
    purchase_agent,
):

    with pytest.raises(ValueError, match="was not found"):
        purchase_agent.get_supplier_purchases(999)


# --------------------------------------------------
# PURCHASE EXPENSE TESTS
# --------------------------------------------------

def test_get_purchase_expenses_returns_purchase(purchase_agent):

    result = purchase_agent.get_purchase_expenses(1)

    assert result["purchase"]["purchase_id"] == 1
    assert result["purchase"]["supplier_name"] == "ABC Electricals"


def test_get_purchase_expenses_returns_expense_details(
    purchase_agent,
):

    result = purchase_agent.get_purchase_expenses(1)

    assert result["total_expenses"] == 1

    expense = result["expenses"][0]

    assert expense["expense_type"] == "TRANSPORT"
    assert expense["amount_paise"] == 100000
    assert expense["recoverable_gst_paise"] == 18000


def test_get_purchase_expenses_returns_allocations(purchase_agent):

    result = purchase_agent.get_purchase_expenses(1)

    expense = result["expenses"][0]

    assert len(expense["allocations"]) == 2
    assert expense["allocated_amount_paise"] == 82000

    assert expense["allocations"][0]["product_name"] == "Metal Box"


def test_get_purchase_expenses_returns_totals(purchase_agent):

    result = purchase_agent.get_purchase_expenses(1)

    assert result["total_amount_paise"] == 100000
    assert result["total_recoverable_gst_paise"] == 18000
    assert result["total_allocated_amount_paise"] == 82000


def test_get_purchase_expenses_returns_empty_expenses(
    purchase_agent,
):

    result = purchase_agent.get_purchase_expenses(2)

    assert result["total_expenses"] == 0
    assert result["expenses"] == []
    assert result["total_amount_paise"] == 0


def test_get_purchase_expenses_rejects_missing_purchase(
    purchase_agent,
):

    with pytest.raises(ValueError, match="was not found"):
        purchase_agent.get_purchase_expenses(999)


# --------------------------------------------------
# PURCHASE COST HISTORY TESTS
# --------------------------------------------------

def test_get_purchase_cost_history_returns_product(purchase_agent):

    result = purchase_agent.get_purchase_cost_history(1)

    assert result["product"]["name"] == "Metal Box"


def test_get_purchase_cost_history_returns_records(purchase_agent):

    result = purchase_agent.get_purchase_cost_history(1)

    assert result["total_records"] == 2
    assert result["returned_records"] == 2


def test_get_purchase_cost_history_returns_landed_cost(
    purchase_agent,
):

    result = purchase_agent.get_purchase_cost_history(1)

    history = result["cost_history"][0]

    assert history["purchase_cost_paise"] == 11000
    assert history["allocated_expense_paise"] == 0
    assert history["landed_cost_paise"] == 11000


def test_get_purchase_cost_history_returns_supplier_information(
    purchase_agent,
):

    result = purchase_agent.get_purchase_cost_history(1)

    assert (
        result["cost_history"][0]["supplier_name"]
        == "ABC Electricals"
    )


def test_get_purchase_cost_history_respects_pagination(
    purchase_agent,
):

    result = purchase_agent.get_purchase_cost_history(
        product_id=1,
        limit=1,
        offset=1,
    )

    assert result["returned_records"] == 1
    assert result["cost_history"][0]["history_id"] == 1


def test_get_purchase_cost_history_rejects_missing_product(
    purchase_agent,
):

    with pytest.raises(ValueError, match="was not found"):
        purchase_agent.get_purchase_cost_history(999)


# --------------------------------------------------
# SUPPLIER SUMMARY TESTS
# --------------------------------------------------

def test_get_supplier_summary_returns_supplier_details(
    purchase_agent,
):

    result = purchase_agent.get_supplier_summary(1)

    assert result["supplier_id"] == 1
    assert result["supplier_name"] == "ABC Electricals"
    assert result["gstin"] == "GSTIN-ABC"


def test_get_supplier_summary_returns_purchase_count(
    purchase_agent,
):

    result = purchase_agent.get_supplier_summary(1)

    assert result["total_purchases"] == 2


def test_get_supplier_summary_returns_purchase_total(
    purchase_agent,
):

    result = purchase_agent.get_supplier_summary(1)

    assert result["total_purchase_amount_paise"] == 6000000


def test_get_supplier_summary_returns_expense_totals(
    purchase_agent,
):

    result = purchase_agent.get_supplier_summary(1)

    assert result["total_expenses_paise"] == 100000
    assert result["total_recoverable_gst_paise"] == 18000


def test_get_supplier_summary_returns_latest_purchase_date(
    purchase_agent,
):

    result = purchase_agent.get_supplier_summary(1)

    assert result["latest_purchase_date"] == "2026-12-22"


def test_get_supplier_summary_handles_supplier_without_purchases(
    purchase_agent,
):

    result = purchase_agent.get_supplier_summary(3)

    assert result["supplier_name"] == "Inactive Supplier"
    assert result["total_purchases"] == 0
    assert result["total_purchase_amount_paise"] == 0
    assert result["total_expenses_paise"] == 0


def test_get_supplier_summary_rejects_missing_supplier(
    purchase_agent,
):

    with pytest.raises(ValueError, match="was not found"):
        purchase_agent.get_supplier_summary(999)


# --------------------------------------------------
# INPUT VALIDATION TESTS
# --------------------------------------------------

@pytest.mark.parametrize("limit", [
    0,
    -1,
    201,
    True,
    "50",
    None,
])
def test_get_purchases_rejects_invalid_limit(
    purchase_agent,
    limit,
):

    with pytest.raises(ValueError):
        purchase_agent.get_purchases(limit=limit)


@pytest.mark.parametrize("offset", [
    -1,
    True,
    "10",
    None,
])
def test_get_purchases_rejects_invalid_offset(
    purchase_agent,
    offset,
):

    with pytest.raises(ValueError):
        purchase_agent.get_purchases(offset=offset)


@pytest.mark.parametrize("invalid_id", [
    0,
    -1,
    True,
    "1",
    None,
])
def test_supplier_purchase_rejects_invalid_id(
    purchase_agent,
    invalid_id,
):

    with pytest.raises(ValueError):
        purchase_agent.get_supplier_purchases(invalid_id)


@pytest.mark.parametrize("invalid_id", [
    0,
    -1,
    True,
    "1",
    None,
])
def test_purchase_details_rejects_invalid_id(
    purchase_agent,
    invalid_id,
):

    with pytest.raises(ValueError):
        purchase_agent.get_purchase_details(invalid_id)


# --------------------------------------------------
# PROCESS DISPATCHER TESTS
# --------------------------------------------------

def test_process_rejects_non_dictionary_task(purchase_agent):

    with pytest.raises(
        ValueError,
        match="Task must be a dictionary",
    ):
        purchase_agent.process("invalid task")


def test_process_rejects_unsupported_operation(purchase_agent):

    with pytest.raises(
        ValueError,
        match="Unsupported purchase operation",
    ):
        purchase_agent.process({
            "operation": "delete_purchase"
        })


def test_process_dispatches_get_purchases(purchase_agent):

    result = purchase_agent.process({
        "operation": "get_purchases",
        "limit": 2,
        "offset": 0,
    })

    assert result["returned_purchases"] == 2


def test_process_dispatches_get_purchase_details(purchase_agent):

    result = purchase_agent.process({
        "operation": "get_purchase_details",
        "purchase_id": 1,
    })

    assert result["purchase"]["purchase_id"] == 1


def test_process_dispatches_get_supplier_purchases(
    purchase_agent,
):

    result = purchase_agent.process({
        "operation": "get_supplier_purchases",
        "supplier_id": 1,
    })

    assert result["total_purchases"] == 2


def test_process_dispatches_get_purchase_expenses(
    purchase_agent,
):

    result = purchase_agent.process({
        "operation": "get_purchase_expenses",
        "purchase_id": 1,
    })

    assert result["total_expenses"] == 1


def test_process_dispatches_get_purchase_cost_history(
    purchase_agent,
):

    result = purchase_agent.process({
        "operation": "get_purchase_cost_history",
        "product_id": 1,
    })

    assert result["total_records"] == 2


def test_process_dispatches_get_supplier_summary(
    purchase_agent,
):

    result = purchase_agent.process({
        "operation": "get_supplier_summary",
        "supplier_id": 1,
    })

    assert result["total_purchases"] == 2


# --------------------------------------------------
# CONNECTION CLEANUP TESTS
# --------------------------------------------------

def test_get_purchases_closes_connection(purchase_agent):

    connection = purchase_agent.connection_factory()

    purchase_agent.get_purchases()

    assert connection.close_calls == 1


def test_get_purchases_closes_connection_on_database_error(
    purchase_agent,
):

    connection = purchase_agent.connection_factory()

    connection.execute("DROP TABLE purchases")
    connection.commit()

    with pytest.raises(sqlite3.OperationalError):
        purchase_agent.get_purchases()

    assert connection.close_calls == 1


def test_get_purchase_details_closes_connection_on_missing_purchase(
    purchase_agent,
):

    connection = purchase_agent.connection_factory()

    with pytest.raises(ValueError):
        purchase_agent.get_purchase_details(999)

    assert connection.close_calls == 1


def test_get_supplier_purchases_closes_connection(
    purchase_agent,
):

    connection = purchase_agent.connection_factory()

    purchase_agent.get_supplier_purchases(1)

    assert connection.close_calls == 1


def test_get_purchase_expenses_closes_connection(
    purchase_agent,
):

    connection = purchase_agent.connection_factory()

    purchase_agent.get_purchase_expenses(1)

    assert connection.close_calls == 1


def test_get_purchase_cost_history_closes_connection(
    purchase_agent,
):

    connection = purchase_agent.connection_factory()

    purchase_agent.get_purchase_cost_history(1)

    assert connection.close_calls == 1


def test_get_supplier_summary_closes_connection(
    purchase_agent,
):

    connection = purchase_agent.connection_factory()

    purchase_agent.get_supplier_summary(1)

    assert connection.close_calls == 1