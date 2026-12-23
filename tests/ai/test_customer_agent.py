
import sqlite3

import pytest

from app.ai.agents.customer_agent import CustomerAgent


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
def customer_agent(tmp_path):
    """Create an isolated customer database for each test."""

    database_path = tmp_path / "customer_test.db"
    connections = []

    # Create the test database and schema.
    connection = sqlite3.connect(database_path)
    connection.row_factory = sqlite3.Row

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

            FOREIGN KEY (customer_id)
                REFERENCES customers(id)
        )
    """)

    # Insert customers.
    connection.executemany("""
        INSERT INTO customers (
            id, name, phone, gstin, address, state, pincode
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
        (
            3,
            "PQR Traders",
            "9876543212",
            "GSTIN-PQR",
            "Vijayawada",
            "Andhra Pradesh",
            "520001",
        ),
    ])

    # Customer 1: one completed and one cancelled invoice.
    # Customer 2: one completed invoice.
    # Customer 3: no invoices.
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
            created_at
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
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
        ),
        (
            2,
            "SALE-002",
            1,
            "2026-12-21",
            500000,
            0,
            500000,
            90000,
            590000,
            "CANCELLED",
            "2026-12-21 11:30:00",
        ),
        (
            3,
            "SALE-003",
            2,
            "2026-12-22",
            2000000,
            100000,
            1900000,
            342000,
            2242000,
            "COMPLETED",
            "2026-12-22 12:30:00",
        ),
    ])

    connection.commit()
    connection.close()

    # Every agent operation gets a fresh tracked connection.
    def connection_factory():
        conn = sqlite3.connect(
            database_path,
            factory=TrackingConnection,
        )
        conn.row_factory = sqlite3.Row
        connections.append(conn)
        return conn

    agent = CustomerAgent(connection_factory=connection_factory)

    return {
        "agent": agent,
        "connections": connections,
        "database_path": database_path,
    }


# --------------------------------------------------
# 1. GET CUSTOMERS
# --------------------------------------------------

def test_get_customers(customer_agent):
    agent = customer_agent["agent"]

    result = agent.get_customers()

    assert result["total_customers"] == 3
    assert result["returned_customers"] == 3
    assert len(result["customers"]) == 3
    assert result["customers"][0]["name"] == "ABC Builders"


def test_get_customers_pagination(customer_agent):
    agent = customer_agent["agent"]

    result = agent.get_customers(limit=2, offset=1)

    assert result["total_customers"] == 3
    assert result["returned_customers"] == 2
    assert result["limit"] == 2
    assert result["offset"] == 1
    assert result["customers"][0]["name"] == "PQR Traders"
    assert result["customers"][1]["name"] == "XYZ Electricals"


def test_get_customers_empty_page(customer_agent):
    agent = customer_agent["agent"]

    result = agent.get_customers(limit=10, offset=10)

    assert result["total_customers"] == 3
    assert result["returned_customers"] == 0
    assert result["customers"] == []


# --------------------------------------------------
# 2. GET CUSTOMER DETAILS
# --------------------------------------------------

def test_get_customer_details(customer_agent):
    agent = customer_agent["agent"]

    result = agent.get_customer_details(1)

    assert result["customer"]["id"] == 1
    assert result["customer"]["name"] == "ABC Builders"
    assert result["customer"]["phone"] == "9876543210"
    assert result["customer"]["gstin"] == "GSTIN-ABC"
    assert result["customer"]["state"] == "Telangana"


def test_get_customer_details_not_found(customer_agent):
    agent = customer_agent["agent"]

    with pytest.raises(ValueError, match="not found"):
        agent.get_customer_details(999)


# --------------------------------------------------
# 3. SEARCH CUSTOMERS
# --------------------------------------------------

@pytest.mark.parametrize(
    "search_term, expected_customer_id",
    [
        ("ABC", 1),
        ("9876543211", 2),
        ("GSTIN-PQR", 3),
        ("Vijayawada", 3),
        ("Andhra Pradesh", 3),
        ("520001", 3),
    ],
)
def test_search_customers(
    customer_agent,
    search_term,
    expected_customer_id,
):
    agent = customer_agent["agent"]

    result = agent.search_customers(search_term)

    assert result["total_customers"] == 1
    assert result["returned_customers"] == 1
    assert result["customers"][0]["id"] == expected_customer_id


def test_search_customers_trims_search_term(customer_agent):
    agent = customer_agent["agent"]

    result = agent.search_customers("  ABC  ")

    assert result["search_term"] == "ABC"
    assert result["total_customers"] == 1


def test_search_customers_no_match(customer_agent):
    agent = customer_agent["agent"]

    result = agent.search_customers("UNKNOWN CUSTOMER")

    assert result["total_customers"] == 0
    assert result["returned_customers"] == 0
    assert result["customers"] == []


def test_search_customers_pagination(customer_agent):
    agent = customer_agent["agent"]

    result = agent.search_customers(
        "Telangana",
        limit=1,
        offset=1,
    )

    assert result["total_customers"] == 2
    assert result["returned_customers"] == 1
    assert result["customers"][0]["id"] == 2


# --------------------------------------------------
# 4. CUSTOMER SUMMARY
# --------------------------------------------------

def test_get_customer_summary(customer_agent):
    agent = customer_agent["agent"]

    result = agent.get_customer_summary(1)

    summary = result["summary"]

    assert result["customer"]["name"] == "ABC Builders"

    assert summary["total_invoices"] == 2
    assert summary["completed_invoices"] == 1
    assert summary["cancelled_invoices"] == 1

    # Cancelled invoice must not inflate financial totals.
    assert summary["subtotal_paise"] == 1000000
    assert summary["discount_paise"] == 50000
    assert summary["taxable_amount_paise"] == 950000
    assert summary["gst_amount_paise"] == 171000
    assert summary["total_sales_paise"] == 1121000

    assert summary["latest_invoice_date"] == "2026-12-21"
    assert summary["latest_completed_invoice_date"] == "2026-12-20"


def test_customer_summary_excludes_cancelled_revenue(customer_agent):
    agent = customer_agent["agent"]

    result = agent.get_customer_summary(1)

    summary = result["summary"]

    assert summary["total_sales_paise"] != 1711000
    assert summary["total_sales_paise"] == 1121000


def test_customer_summary_for_customer_without_invoices(
    customer_agent,
):
    agent = customer_agent["agent"]

    result = agent.get_customer_summary(3)

    summary = result["summary"]

    assert summary["total_invoices"] == 0

    # SQLite SUM() over no matching rows returns NULL.
    # The current implementation may return None here.
    assert summary["completed_invoices"] == 0
    assert summary["cancelled_invoices"] == 0

    assert summary["subtotal_paise"] == 0
    assert summary["discount_paise"] == 0
    assert summary["taxable_amount_paise"] == 0
    assert summary["gst_amount_paise"] == 0
    assert summary["total_sales_paise"] == 0

    assert summary["latest_invoice_date"] is None
    assert summary["latest_completed_invoice_date"] is None


def test_customer_summary_not_found(customer_agent):
    agent = customer_agent["agent"]

    with pytest.raises(ValueError, match="not found"):
        agent.get_customer_summary(999)


# --------------------------------------------------
# 5. CUSTOMER ACTIVITY
# --------------------------------------------------

def test_get_customer_activity(customer_agent):
    agent = customer_agent["agent"]

    result = agent.get_customer_activity(1)

    assert result["customer"]["name"] == "ABC Builders"
    assert result["total_invoices"] == 2
    assert result["returned_invoices"] == 2

    # Newest invoice first.
    assert result["invoices"][0]["invoice_number"] == "SALE-002"
    assert result["invoices"][0]["status"] == "CANCELLED"

    assert result["invoices"][1]["invoice_number"] == "SALE-001"
    assert result["invoices"][1]["status"] == "COMPLETED"


def test_customer_activity_pagination(customer_agent):
    agent = customer_agent["agent"]

    result = agent.get_customer_activity(
        customer_id=1,
        limit=1,
        offset=1,
    )

    assert result["total_invoices"] == 2
    assert result["returned_invoices"] == 1
    assert result["invoices"][0]["invoice_number"] == "SALE-001"


def test_customer_activity_for_customer_without_invoices(
    customer_agent,
):
    agent = customer_agent["agent"]

    result = agent.get_customer_activity(3)

    assert result["total_invoices"] == 0
    assert result["returned_invoices"] == 0
    assert result["invoices"] == []


def test_customer_activity_not_found(customer_agent):
    agent = customer_agent["agent"]

    with pytest.raises(ValueError, match="not found"):
        agent.get_customer_activity(999)


# --------------------------------------------------
# 6. INPUT VALIDATION
# --------------------------------------------------

@pytest.mark.parametrize(
    "customer_id",
    [
        0,
        -1,
        True,
        False,
        "1",
        None,
        1.5,
    ],
)
def test_invalid_customer_id(customer_agent, customer_id):
    agent = customer_agent["agent"]

    with pytest.raises(ValueError):
        agent.get_customer_details(customer_id)


@pytest.mark.parametrize(
    "limit",
    [
        0,
        -1,
        201,
        True,
        False,
        "10",
        1.5,
        None,
    ],
)
def test_invalid_limit(customer_agent, limit):
    agent = customer_agent["agent"]

    with pytest.raises(ValueError):
        agent.get_customers(limit=limit)


@pytest.mark.parametrize(
    "offset",
    [
        -1,
        True,
        False,
        "10",
        1.5,
        None,
    ],
)
def test_invalid_offset(customer_agent, offset):
    agent = customer_agent["agent"]

    with pytest.raises(ValueError):
        agent.get_customers(offset=offset)


@pytest.mark.parametrize(
    "search_term",
    [
        "",
        "   ",
        None,
        123,
        True,
        "A" * 151,
    ],
)
def test_invalid_search_term(customer_agent, search_term):
    agent = customer_agent["agent"]

    with pytest.raises(ValueError):
        agent.search_customers(search_term)


# --------------------------------------------------
# 7. CONNECTION CLEANUP
# --------------------------------------------------

def test_database_connections_are_closed(customer_agent):
    agent = customer_agent["agent"]
    connections = customer_agent["connections"]

    agent.get_customers()
    agent.get_customer_details(1)
    agent.search_customers("ABC")
    agent.get_customer_summary(1)
    agent.get_customer_activity(1)

    assert len(connections) == 5

    assert all(
        connection.close_calls == 1
        for connection in connections
    )


def test_connection_closed_when_customer_not_found(
    customer_agent,
):
    agent = customer_agent["agent"]
    connections = customer_agent["connections"]

    with pytest.raises(ValueError):
        agent.get_customer_details(999)

    assert len(connections) == 1
    assert connections[0].close_calls == 1


# --------------------------------------------------
# 8. TASK DISPATCHER
# --------------------------------------------------

def test_process_get_customers(customer_agent):
    agent = customer_agent["agent"]

    result = agent.process({
        "operation": "get_customers",
        "limit": 2,
        "offset": 0,
    })

    assert result["total_customers"] == 3
    assert result["returned_customers"] == 2


def test_process_get_customer_details(customer_agent):
    agent = customer_agent["agent"]

    result = agent.process({
        "operation": "get_customer_details",
        "customer_id": 1,
    })

    assert result["customer"]["name"] == "ABC Builders"


def test_process_search_customers(customer_agent):
    agent = customer_agent["agent"]

    result = agent.process({
        "operation": "search_customers",
        "search_term": "ABC",
    })

    assert result["total_customers"] == 1


def test_process_get_customer_summary(customer_agent):
    agent = customer_agent["agent"]

    result = agent.process({
        "operation": "get_customer_summary",
        "customer_id": 1,
    })

    assert result["summary"]["total_invoices"] == 2


def test_process_get_customer_activity(customer_agent):
    agent = customer_agent["agent"]

    result = agent.process({
        "operation": "get_customer_activity",
        "customer_id": 1,
    })

    assert result["total_invoices"] == 2


def test_process_unsupported_operation(customer_agent):
    agent = customer_agent["agent"]

    with pytest.raises(ValueError, match="Unsupported customer operation"):
        agent.process({
            "operation": "unknown_operation",
        })


def test_process_rejects_non_dictionary_task(customer_agent):
    agent = customer_agent["agent"]

    with pytest.raises(ValueError, match="Task must be a dictionary"):
        agent.process("invalid task")


# --------------------------------------------------
# 9. BASE AGENT INTEGRATION
# --------------------------------------------------

def test_customer_agent_run_success(customer_agent):
    agent = customer_agent["agent"]

    result = agent.run({
        "operation": "get_customers",
    })

    assert result.status == "completed"
    assert result.agent_id == "customer_agent"
    assert result.data["total_customers"] == 3


def test_customer_agent_run_failure(customer_agent):
    agent = customer_agent["agent"]

    result = agent.run({
        "operation": "unsupported_operation",
    })

    assert result.status == "failed"
    assert result.agent_id == "customer_agent"
    assert result.error is not None