
import sqlite3

from app.ai.runtime import create_ai_runtime


# --------------------------------------------------
# TEST DATABASE FACTORIES
# --------------------------------------------------

def create_test_inventory_connection():
    """Create an isolated inventory database for runtime tests."""

    connection = sqlite3.connect(":memory:")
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

    connection.execute("""
        INSERT INTO units (id, name, abbreviation)
        VALUES (1, 'Piece', 'PCS')
    """)

    connection.execute("""
        INSERT INTO products (
            id,
            sku,
            name,
            stock_unit_id,
            purchase_cost_paise,
            is_active
        )
        VALUES (1, 'SKU001', 'Metal Box', 1, 2500, 1)
    """)

    connection.commit()

    return connection


def create_test_customer_connection():
    """Create an isolated customer database for runtime tests."""

    connection = sqlite3.connect(":memory:")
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
        INSERT INTO customers (
            id,
            name,
            phone,
            gstin,
            address,
            state,
            pincode
        )
        VALUES (
            1,
            'ABC Builders',
            '9876543210',
            'GSTIN-ABC',
            'Hyderabad',
            'Telangana',
            '500001'
        )
    """)

    connection.commit()

    return connection


# --------------------------------------------------
# RUNTIME REGISTRATION TESTS
# --------------------------------------------------

def test_runtime_registers_all_agents():
    runtime = create_ai_runtime()

    registry = runtime["registry"]

    main_agent = runtime["main_agent"]
    supervisor = runtime["supervisor"]
    inventory_agent = runtime["inventory_agent"]
    purchase_agent = runtime["purchase_agent"]
    sales_agent = runtime["sales_agent"]
    customer_agent = runtime["customer_agent"]

    assert registry.get("main_agent") is main_agent
    assert registry.get("supervisor_agent") is supervisor
    assert registry.get("inventory_agent") is inventory_agent
    assert registry.get("purchase_agent") is purchase_agent
    assert registry.get("sales_agent") is sales_agent
    assert registry.get("customer_agent") is customer_agent

    assert registry.count() == 6


def test_runtime_shares_infrastructure():
    runtime = create_ai_runtime()

    main_agent = runtime["main_agent"]
    supervisor = runtime["supervisor"]

    assert main_agent.registry is runtime["registry"]
    assert main_agent.task_manager is runtime["task_manager"]
    assert main_agent.message_bus is runtime["message_bus"]

    assert supervisor.registry is runtime["registry"]
    assert supervisor.task_manager is runtime["task_manager"]
    assert supervisor.message_bus is runtime["message_bus"]


def test_runtime_connects_monitoring_engine():
    runtime = create_ai_runtime()

    monitoring_engine = runtime["monitoring_engine"]

    assert monitoring_engine.supervisor is runtime["supervisor"]
    assert monitoring_engine.interval_seconds == 30
    assert monitoring_engine.get_status()["running"] is False


# --------------------------------------------------
# INDIVIDUAL AGENT REGISTRATION TESTS
# --------------------------------------------------

def test_runtime_inventory_agent_registration():
    runtime = create_ai_runtime()

    inventory_agent = runtime["inventory_agent"]
    registry = runtime["registry"]

    assert inventory_agent.agent_id == "inventory_agent"
    assert inventory_agent.name == "Inventory Agent"
    assert inventory_agent.department == "Inventory"

    assert registry.get("inventory_agent") is inventory_agent


def test_runtime_purchase_agent_registration():
    runtime = create_ai_runtime()

    purchase_agent = runtime["purchase_agent"]
    registry = runtime["registry"]

    assert purchase_agent.agent_id == "purchase_agent"
    assert purchase_agent.name == "Purchase Agent"
    assert purchase_agent.department == "Purchase"

    assert registry.get("purchase_agent") is purchase_agent


def test_runtime_sales_agent_registration():
    runtime = create_ai_runtime()

    sales_agent = runtime["sales_agent"]
    registry = runtime["registry"]

    assert sales_agent.agent_id == "sales_agent"
    assert sales_agent.name == "Sales Agent"
    assert sales_agent.department == "Sales"

    assert registry.get("sales_agent") is sales_agent


def test_runtime_customer_agent_registration():
    runtime = create_ai_runtime()

    customer_agent = runtime["customer_agent"]
    registry = runtime["registry"]

    assert customer_agent.agent_id == "customer_agent"
    assert customer_agent.name == "Customer Agent"
    assert customer_agent.department == "Customer"

    assert registry.get("customer_agent") is customer_agent


# --------------------------------------------------
# MAIN AGENT DELEGATION TESTS
# --------------------------------------------------

def test_main_agent_delegates_to_inventory_agent():
    runtime = create_ai_runtime()

    main_agent = runtime["main_agent"]
    inventory_agent = runtime["inventory_agent"]

    # Inject isolated database connection factory.
    inventory_agent.connection_factory = (
        create_test_inventory_connection
    )

    response = main_agent.process({
        "agent_id": "inventory_agent",
        "description": "Retrieve current inventory",
        "payload": {
            "operation": "get_inventory"
        },
    })

    department_report = response["department_report"]

    assert department_report["agent_id"] == "inventory_agent"
    assert department_report["agent_name"] == "Inventory Agent"
    assert department_report["status"] == "completed"

    inventory_result = department_report["result"]["data"]

    assert inventory_result["total_products"] == 1
    assert inventory_result["inventory"][0]["product_name"] == "Metal Box"
    assert inventory_result["inventory"][0]["available_stock"] == 0

    # Confirm that task execution was recorded.
    assert runtime["task_manager"].count() == 1


def test_main_agent_delegates_to_customer_agent():
    runtime = create_ai_runtime()

    main_agent = runtime["main_agent"]
    customer_agent = runtime["customer_agent"]

    # Inject isolated database connection factory.
    customer_agent.connection_factory = (
        create_test_customer_connection
    )

    response = main_agent.process({
        "agent_id": "customer_agent",
        "description": "Retrieve customer records",
        "payload": {
            "operation": "get_customers"
        },
    })

    department_report = response["department_report"]

    assert department_report["agent_id"] == "customer_agent"
    assert department_report["agent_name"] == "Customer Agent"
    assert department_report["status"] == "completed"

    customer_result = department_report["result"]["data"]

    assert customer_result["total_customers"] == 1
    assert customer_result["returned_customers"] == 1
    assert customer_result["customers"][0]["name"] == "ABC Builders"

    # Confirm that task execution was recorded.
    assert runtime["task_manager"].count() == 1
