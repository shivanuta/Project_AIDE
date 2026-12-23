
import sqlite3

import pytest

from app.ai.agents.sales_agent import SalesAgent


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
def sales_agent():
    """Create an isolated in-memory sales database."""

    connection = sqlite3.connect(
        ":memory:",
        factory=TrackingConnection,
    )

    connection.row_factory = sqlite3.Row

    # Customers
    connection.execute("""
        CREATE TABLE customers (
            id INTEGER PRIMARY KEY,
            name TEXT NOT NULL,
            phone TEXT,
            gstin TEXT,
            address TEXT,
            state TEXT,
            pincode TEXT
        )
    """)

    # Products
    connection.execute("""
        CREATE TABLE products (
            id INTEGER PRIMARY KEY,
            sku TEXT,
            name TEXT
        )
    """)

    # Sales invoices
    connection.execute("""
        CREATE TABLE sales (
            id INTEGER PRIMARY KEY,
            invoice_number TEXT NOT NULL UNIQUE,
            customer_id INTEGER NOT NULL,
            invoice_date TEXT NOT NULL,

            subtotal_paise INTEGER NOT NULL DEFAULT 0,
            discount_paise INTEGER NOT NULL DEFAULT 0,
            taxable_amount_paise INTEGER NOT NULL DEFAULT 0,
            gst_amount_paise INTEGER NOT NULL DEFAULT 0,
            total_amount_paise INTEGER NOT NULL DEFAULT 0,

            status TEXT NOT NULL DEFAULT 'COMPLETED',
            created_at TEXT DEFAULT CURRENT_TIMESTAMP,

            place_of_supply_state TEXT,
            supply_type TEXT,

            cgst_paise INTEGER NOT NULL DEFAULT 0,
            sgst_paise INTEGER NOT NULL DEFAULT 0,
            igst_paise INTEGER NOT NULL DEFAULT 0,

            FOREIGN KEY (customer_id)
                REFERENCES customers(id)
        )
    """)

    # Sales invoice items
    connection.execute("""
        CREATE TABLE sales_items (
            id INTEGER PRIMARY KEY,
            sale_id INTEGER NOT NULL,
            product_id INTEGER NOT NULL,

            product_name TEXT NOT NULL,
            sku TEXT,
            hsn_code TEXT,

            quantity REAL NOT NULL,
            unit_price_paise INTEGER NOT NULL,
            discount_bps INTEGER NOT NULL DEFAULT 0,

            subtotal_paise INTEGER NOT NULL,
            discount_paise INTEGER NOT NULL,
            taxable_amount_paise INTEGER NOT NULL,

            gst_rate_bps INTEGER NOT NULL,
            gst_amount_paise INTEGER NOT NULL,
            total_amount_paise INTEGER NOT NULL,

            cgst_paise INTEGER NOT NULL DEFAULT 0,
            sgst_paise INTEGER NOT NULL DEFAULT 0,
            igst_paise INTEGER NOT NULL DEFAULT 0,

            FOREIGN KEY (sale_id)
                REFERENCES sales(id),

            FOREIGN KEY (product_id)
                REFERENCES products(id)
        )
    """)

    # Customers
    connection.executemany("""
        INSERT INTO customers (
            id,
            name,
            phone,
            gstin,
            address,
            state,
            pincode
        )
        VALUES (?, ?, ?, ?, ?, ?, ?)
    """, [
        (
            1,
            "ABC Builders",
            "9876543210",
            "GSTIN-ABC",
            "Hyderabad",
            "Telangana",
            "500001",
        ),
        (
            2,
            "XYZ Electricals",
            "9876543211",
            "GSTIN-XYZ",
            "Secunderabad",
            "Telangana",
            "500003",
        ),
    ])

    # Products
    connection.executemany("""
        INSERT INTO products (
            id,
            sku,
            name
        )
        VALUES (?, ?, ?)
    """, [
        (1, "BOX-001", "Metal Box"),
        (2, "WIRE-001", "Electrical Wire"),
        (3, "SW-001", "Switch"),
    ])

    # Sales invoices
    connection.executemany("""
        INSERT INTO sales (
            id,
            invoice_number,
            customer_id,
            invoice_date,
            subtotal_paise,
            discount_paise,
            taxable_amount_paise,
            gst_amount_paise,
            total_amount_paise,
            status,
            created_at,
            place_of_supply_state,
            supply_type,
            cgst_paise,
            sgst_paise,
            igst_paise
        )
        VALUES (
            ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?
        )
    """, [
        (
            1,
            "SALE-001",
            1,
            "2026-12-20",
            1000000,
            50000,
            950000,
            171000,
            1121000,
            "COMPLETED",
            "2026-12-20 10:30:00",
            "Telangana",
            "INTRA_STATE",
            85500,
            85500,
            0,
        ),
        (
            2,
            "SALE-002",
            2,
            "2026-12-21",
            2000000,
            100000,
            1900000,
            342000,
            2242000,
            "COMPLETED",
            "2026-12-21 11:30:00",
            "Telangana",
            "INTRA_STATE",
            171000,
            171000,
            0,
        ),
        (
            3,
            "SALE-003",
            1,
            "2026-12-22",
            500000,
            0,
            500000,
            90000,
            590000,
            "CANCELLED",
            "2026-12-22 12:30:00",
            "Karnataka",
            "INTER_STATE",
            0,
            0,
            90000,
        ),
    ])

    # Sales items
    connection.executemany("""
        INSERT INTO sales_items (
            id,
            sale_id,
            product_id,
            product_name,
            sku,
            hsn_code,
            quantity,
            unit_price_paise,
            discount_bps,
            subtotal_paise,
            discount_paise,
            taxable_amount_paise,
            gst_rate_bps,
            gst_amount_paise,
            total_amount_paise,
            cgst_paise,
            sgst_paise,
            igst_paise
        )
        VALUES (
            ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?
        )
    """, [
        (
            1, 1, 1,
            "Metal Box", "BOX-001", "85381000",
            10, 100000, 500,
            1000000, 50000, 950000,
            1800, 171000, 1121000,
            85500, 85500, 0,
        ),
        (
            2, 2, 2,
            "Electrical Wire", "WIRE-001", "85444900",
            20, 100000, 500,
            2000000, 100000, 1900000,
            1800, 342000, 2242000,
            171000, 171000, 0,
        ),
        (
            3, 3, 1,
            "Metal Box", "BOX-001", "85381000",
            5, 100000, 0,
            500000, 0, 500000,
            1800, 90000, 590000,
            0, 0, 90000,
        ),
    ])

    connection.commit()

    agent = SalesAgent(
        connection_factory=lambda: connection
    )

    yield agent

    if connection.close_calls == 0:
        connection.close()


# --------------------------------------------------
# AGENT INITIALIZATION TESTS
# --------------------------------------------------

def test_sales_agent_initialization(sales_agent):

    assert sales_agent.agent_id == "sales_agent"
    assert sales_agent.name == "Sales Agent"
    assert sales_agent.department == "Sales"

    expected_capabilities = {
        "get_sales",
        "get_sale_details",
        "get_customer_sales",
        "get_sales_summary",
        "get_product_sales",
    }

    assert set(sales_agent.capabilities) == expected_capabilities


# --------------------------------------------------
# SALES RETRIEVAL TESTS
# --------------------------------------------------

def test_get_sales_returns_all_invoices(sales_agent):

    result = sales_agent.get_sales()

    assert result["total_invoices"] == 3
    assert result["returned_invoices"] == 3
    assert len(result["sales"]) == 3


def test_get_sales_returns_customer_names(sales_agent):

    result = sales_agent.get_sales()

    assert result["sales"][0]["customer_name"] == "ABC Builders"
    assert result["sales"][1]["customer_name"] == "XYZ Electricals"


def test_get_sales_returns_latest_first(sales_agent):

    result = sales_agent.get_sales()

    assert [
        row["sale_id"]
        for row in result["sales"]
    ] == [3, 2, 1]


def test_get_sales_returns_financial_values(sales_agent):

    result = sales_agent.get_sales()

    sale = result["sales"][0]

    assert sale["invoice_number"] == "SALE-003"
    assert sale["total_amount_paise"] == 590000
    assert sale["status"] == "CANCELLED"


def test_get_sales_returns_gst_breakup(sales_agent):

    result = sales_agent.get_sales()

    sale = result["sales"][0]

    assert sale["cgst_paise"] == 0
    assert sale["sgst_paise"] == 0
    assert sale["igst_paise"] == 90000


def test_get_sales_respects_limit(sales_agent):

    result = sales_agent.get_sales(limit=2)

    assert result["total_invoices"] == 3
    assert result["returned_invoices"] == 2


def test_get_sales_respects_offset(sales_agent):

    result = sales_agent.get_sales(
        limit=2,
        offset=1,
    )

    assert result["returned_invoices"] == 2
    assert result["sales"][0]["sale_id"] == 2


def test_get_sales_returns_empty_page(sales_agent):

    result = sales_agent.get_sales(
        limit=50,
        offset=10,
    )

    assert result["total_invoices"] == 3
    assert result["returned_invoices"] == 0
    assert result["sales"] == []


# --------------------------------------------------
# SALES DETAILS TESTS
# --------------------------------------------------

def test_get_sale_details_returns_invoice(sales_agent):

    result = sales_agent.get_sale_details(1)

    assert result["sale"]["sale_id"] == 1
    assert result["sale"]["invoice_number"] == "SALE-001"
    assert result["sale"]["customer_name"] == "ABC Builders"


def test_get_sale_details_returns_customer_information(
    sales_agent,
):

    result = sales_agent.get_sale_details(1)

    sale = result["sale"]

    assert sale["customer_phone"] == "9876543210"
    assert sale["customer_gstin"] == "GSTIN-ABC"
    assert sale["customer_state"] == "Telangana"


def test_get_sale_details_returns_items(sales_agent):

    result = sales_agent.get_sale_details(1)

    assert result["total_items"] == 1
    assert result["items"][0]["product_name"] == "Metal Box"


def test_get_sale_details_returns_item_financial_values(
    sales_agent,
):

    result = sales_agent.get_sale_details(1)

    item = result["items"][0]

    assert item["quantity"] == 10
    assert item["unit_price_paise"] == 100000
    assert item["discount_paise"] == 50000
    assert item["gst_amount_paise"] == 171000
    assert item["total_amount_paise"] == 1121000


def test_get_sale_details_returns_gst_breakup(sales_agent):

    result = sales_agent.get_sale_details(1)

    item = result["items"][0]

    assert item["cgst_paise"] == 85500
    assert item["sgst_paise"] == 85500
    assert item["igst_paise"] == 0


def test_get_sale_details_rejects_missing_sale(sales_agent):

    with pytest.raises(ValueError, match="was not found"):
        sales_agent.get_sale_details(999)


# --------------------------------------------------
# CUSTOMER SALES TESTS
# --------------------------------------------------

def test_get_customer_sales_returns_customer(sales_agent):

    result = sales_agent.get_customer_sales(1)

    assert result["customer"]["name"] == "ABC Builders"
    assert result["customer"]["gstin"] == "GSTIN-ABC"


def test_get_customer_sales_returns_matching_invoices(
    sales_agent,
):

    result = sales_agent.get_customer_sales(1)

    assert result["summary"]["total_invoices"] == 2

    assert [
        row["invoice_number"]
        for row in result["invoices"]
    ] == ["SALE-003", "SALE-001"]


def test_get_customer_sales_returns_completed_and_cancelled_counts(
    sales_agent,
):

    result = sales_agent.get_customer_sales(1)

    summary = result["summary"]

    assert summary["completed_invoices"] == 1
    assert summary["cancelled_invoices"] == 1


def test_get_customer_sales_excludes_cancelled_from_revenue(
    sales_agent,
):

    result = sales_agent.get_customer_sales(1)

    assert result["summary"]["total_sales_paise"] == 1121000


def test_get_customer_sales_respects_pagination(sales_agent):

    result = sales_agent.get_customer_sales(
        customer_id=1,
        limit=1,
        offset=1,
    )

    assert result["returned_invoices"] == 1
    assert result["invoices"][0]["invoice_number"] == "SALE-001"


def test_get_customer_sales_rejects_missing_customer(
    sales_agent,
):

    with pytest.raises(ValueError, match="was not found"):
        sales_agent.get_customer_sales(999)


# --------------------------------------------------
# SALES SUMMARY TESTS
# --------------------------------------------------

def test_get_sales_summary_returns_invoice_counts(sales_agent):

    result = sales_agent.get_sales_summary()

    summary = result["summary"]

    assert summary["total_invoices"] == 3
    assert summary["completed_invoices"] == 2
    assert summary["cancelled_invoices"] == 1


def test_get_sales_summary_returns_completed_revenue(
    sales_agent,
):

    result = sales_agent.get_sales_summary()

    summary = result["summary"]

    assert summary["subtotal_paise"] == 3000000
    assert summary["discount_paise"] == 150000
    assert summary["taxable_amount_paise"] == 2850000
    assert summary["gst_amount_paise"] == 513000
    assert summary["total_sales_paise"] == 3363000


def test_get_sales_summary_returns_gst_breakup(sales_agent):

    result = sales_agent.get_sales_summary()

    summary = result["summary"]

    assert summary["cgst_paise"] == 256500
    assert summary["sgst_paise"] == 256500
    assert summary["igst_paise"] == 0


def test_get_sales_summary_returns_period(sales_agent):

    result = sales_agent.get_sales_summary(
        start_date="2026-12-20",
        end_date="2026-12-21",
    )

    assert result["period"]["start_date"] == "2026-12-20"
    assert result["period"]["end_date"] == "2026-12-21"


def test_get_sales_summary_filters_by_start_date(sales_agent):

    result = sales_agent.get_sales_summary(
        start_date="2026-12-21",
    )

    summary = result["summary"]

    assert summary["total_invoices"] == 2
    assert summary["completed_invoices"] == 1
    assert summary["total_sales_paise"] == 2242000


def test_get_sales_summary_filters_by_end_date(sales_agent):

    result = sales_agent.get_sales_summary(
        end_date="2026-12-20",
    )

    summary = result["summary"]

    assert summary["total_invoices"] == 1
    assert summary["completed_invoices"] == 1
    assert summary["total_sales_paise"] == 1121000


def test_get_sales_summary_filters_by_date_range(sales_agent):

    result = sales_agent.get_sales_summary(
        start_date="2026-12-20",
        end_date="2026-12-21",
    )

    summary = result["summary"]

    assert summary["total_invoices"] == 2
    assert summary["completed_invoices"] == 2
    assert summary["total_sales_paise"] == 3363000


def test_get_sales_summary_returns_monthly_breakdown(
    sales_agent,
):

    result = sales_agent.get_sales_summary()

    monthly = result["monthly_breakdown"]

    assert len(monthly) == 1
    assert monthly[0]["month"] == "2026-12"
    assert monthly[0]["total_invoices"] == 2
    assert monthly[0]["total_sales_paise"] == 3363000


def test_get_sales_summary_monthly_breakdown_excludes_cancelled(
    sales_agent,
):

    result = sales_agent.get_sales_summary()

    monthly = result["monthly_breakdown"]

    assert monthly[0]["total_invoices"] == 2


# --------------------------------------------------
# PRODUCT SALES TESTS
# --------------------------------------------------

def test_get_product_sales_returns_all_products(sales_agent):

    result = sales_agent.get_product_sales()

    assert result["total_products"] == 2
    assert result["returned_products"] == 2


def test_get_product_sales_returns_product_information(
    sales_agent,
):

    result = sales_agent.get_product_sales()

    products = {
        row["product_id"]: row
        for row in result["products"]
    }

    assert products[1]["product_name"] == "Metal Box"
    assert products[2]["product_name"] == "Electrical Wire"


def test_get_product_sales_returns_quantities(sales_agent):

    result = sales_agent.get_product_sales()

    products = {
        row["product_id"]: row
        for row in result["products"]
    }

    assert products[1]["total_quantity"] == 10
    assert products[2]["total_quantity"] == 20


def test_get_product_sales_returns_revenue(sales_agent):

    result = sales_agent.get_product_sales()

    products = {
        row["product_id"]: row
        for row in result["products"]
    }

    assert products[1]["total_sales_paise"] == 1121000
    assert products[2]["total_sales_paise"] == 2242000


def test_get_product_sales_excludes_cancelled_invoices(
    sales_agent,
):

    result = sales_agent.get_product_sales(product_id=1)

    product = result["products"][0]

    assert product["total_quantity"] == 10
    assert product["total_sales_paise"] == 1121000


def test_get_product_sales_filters_by_product_id(sales_agent):

    result = sales_agent.get_product_sales(product_id=2)

    assert result["total_products"] == 1
    assert result["products"][0]["product_name"] == "Electrical Wire"


def test_get_product_sales_filters_by_date_range(sales_agent):

    result = sales_agent.get_product_sales(
        start_date="2026-12-20",
        end_date="2026-12-20",
    )

    assert result["total_products"] == 1
    assert result["products"][0]["product_id"] == 1


def test_get_product_sales_respects_pagination(sales_agent):

    result = sales_agent.get_product_sales(
        limit=1,
        offset=1,
    )

    assert result["total_products"] == 2
    assert result["returned_products"] == 1


def test_get_product_sales_rejects_missing_product(sales_agent):

    with pytest.raises(ValueError, match="was not found"):
        sales_agent.get_product_sales(product_id=999)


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
def test_sales_rejects_invalid_limit(sales_agent, limit):

    with pytest.raises(ValueError):
        sales_agent.get_sales(limit=limit)


@pytest.mark.parametrize("offset", [
    -1,
    True,
    "10",
    None,
])
def test_sales_rejects_invalid_offset(sales_agent, offset):

    with pytest.raises(ValueError):
        sales_agent.get_sales(offset=offset)


@pytest.mark.parametrize("invalid_id", [
    0,
    -1,
    True,
    "1",
    None,
])
def test_sale_details_rejects_invalid_id(
    sales_agent,
    invalid_id,
):

    with pytest.raises(ValueError):
        sales_agent.get_sale_details(invalid_id)


@pytest.mark.parametrize("invalid_id", [
    0,
    -1,
    True,
    "1",
    None,
])
def test_customer_sales_rejects_invalid_id(
    sales_agent,
    invalid_id,
):

    with pytest.raises(ValueError):
        sales_agent.get_customer_sales(invalid_id)


@pytest.mark.parametrize("invalid_id", [
    0,
    -1,
    True,
    "1",
])
def test_product_sales_rejects_invalid_id(
    sales_agent,
    invalid_id,
):

    with pytest.raises(ValueError):
        sales_agent.get_product_sales(
            product_id=invalid_id
        )


@pytest.mark.parametrize("invalid_date", [
    "2026-13-01",
    "2026-02-30",
    "invalid",
    "2026/12/20",
    20261220,
])
def test_sales_summary_rejects_invalid_start_date(
    sales_agent,
    invalid_date,
):

    with pytest.raises(ValueError):
        sales_agent.get_sales_summary(
            start_date=invalid_date
        )


@pytest.mark.parametrize("invalid_date", [
    "2026-13-01",
    "2026-02-30",
    "invalid",
    "2026/12/20",
    20261220,
])
def test_sales_summary_rejects_invalid_end_date(
    sales_agent,
    invalid_date,
):

    with pytest.raises(ValueError):
        sales_agent.get_sales_summary(
            end_date=invalid_date
        )


def test_sales_summary_rejects_reversed_date_range(
    sales_agent,
):

    with pytest.raises(
        ValueError,
        match="start_date cannot be later",
    ):
        sales_agent.get_sales_summary(
            start_date="2026-12-22",
            end_date="2026-12-20",
        )


def test_product_sales_rejects_reversed_date_range(
    sales_agent,
):

    with pytest.raises(
        ValueError,
        match="start_date cannot be later",
    ):
        sales_agent.get_product_sales(
            start_date="2026-12-22",
            end_date="2026-12-20",
        )


# --------------------------------------------------
# PROCESS DISPATCHER TESTS
# --------------------------------------------------

def test_process_rejects_non_dictionary_task(sales_agent):

    with pytest.raises(
        ValueError,
        match="Task must be a dictionary",
    ):
        sales_agent.process("invalid task")


def test_process_rejects_unsupported_operation(sales_agent):

    with pytest.raises(
        ValueError,
        match="Unsupported sales operation",
    ):
        sales_agent.process({
            "operation": "delete_sale"
        })


def test_process_dispatches_get_sales(sales_agent):

    result = sales_agent.process({
        "operation": "get_sales",
        "limit": 2,
    })

    assert result["returned_invoices"] == 2


def test_process_dispatches_get_sale_details(sales_agent):

    result = sales_agent.process({
        "operation": "get_sale_details",
        "sale_id": 1,
    })

    assert result["sale"]["invoice_number"] == "SALE-001"


def test_process_dispatches_get_customer_sales(sales_agent):

    result = sales_agent.process({
        "operation": "get_customer_sales",
        "customer_id": 1,
    })

    assert result["summary"]["total_invoices"] == 2


def test_process_dispatches_get_sales_summary(sales_agent):

    result = sales_agent.process({
        "operation": "get_sales_summary",
        "start_date": "2026-12-20",
        "end_date": "2026-12-21",
    })

    assert result["summary"]["total_sales_paise"] == 3363000


def test_process_dispatches_get_product_sales(sales_agent):

    result = sales_agent.process({
        "operation": "get_product_sales",
        "product_id": 1,
    })

    assert result["total_products"] == 1


# --------------------------------------------------
# BASE AGENT INTEGRATION TESTS
# --------------------------------------------------

def test_run_returns_agent_result(sales_agent):

    result = sales_agent.run({
        "operation": "get_sales",
    })

    assert result.agent_id == "sales_agent"
    assert result.status == "completed"
    assert result.error is None
    assert result.data["total_invoices"] == 3


def test_run_returns_failed_result_for_invalid_task(
    sales_agent,
):

    result = sales_agent.run("invalid task")

    assert result.status == "failed"
    assert result.error == "Task must be a dictionary"
    assert sales_agent.status == "error"


def test_get_info_returns_sales_agent_information(
    sales_agent,
):

    info = sales_agent.get_info()

    assert info["agent_id"] == "sales_agent"
    assert info["name"] == "Sales Agent"
    assert info["department"] == "Sales"
    assert set(info["capabilities"]) == set(
        sales_agent.capabilities
    )


# --------------------------------------------------
# CONNECTION CLEANUP TESTS
# --------------------------------------------------

def test_get_sales_closes_connection(sales_agent):

    connection = sales_agent.connection_factory()

    sales_agent.get_sales()

    assert connection.close_calls == 1


def test_get_sales_closes_connection_on_database_error(
    sales_agent,
):

    connection = sales_agent.connection_factory()

    connection.execute("DROP TABLE sales")
    connection.commit()

    with pytest.raises(sqlite3.OperationalError):
        sales_agent.get_sales()

    assert connection.close_calls == 1


def test_get_sale_details_closes_connection(
    sales_agent,
):

    connection = sales_agent.connection_factory()

    sales_agent.get_sale_details(1)

    assert connection.close_calls == 1


def test_get_sale_details_closes_connection_on_missing_sale(
    sales_agent,
):

    connection = sales_agent.connection_factory()

    with pytest.raises(ValueError):
        sales_agent.get_sale_details(999)

    assert connection.close_calls == 1


def test_get_customer_sales_closes_connection(
    sales_agent,
):

    connection = sales_agent.connection_factory()

    sales_agent.get_customer_sales(1)

    assert connection.close_calls == 1


def test_get_sales_summary_closes_connection(
    sales_agent,
):

    connection = sales_agent.connection_factory()

    sales_agent.get_sales_summary()

    assert connection.close_calls == 1


def test_get_product_sales_closes_connection(
    sales_agent,
):

    connection = sales_agent.connection_factory()

    sales_agent.get_product_sales()

    assert connection.close_calls == 1