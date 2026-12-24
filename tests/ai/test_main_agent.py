
import pytest

from app.ai.core.base_agent import BaseAgent
from app.ai.core.agent_registry import AgentRegistry
from app.ai.core.agent_authorization import AgentAuthorization
from app.ai.core.task_manager import TaskManager
from app.ai.communication.message_bus import MessageBus
from app.ai.agents.main_agent import MainAgent


class MockInventoryAgent(BaseAgent):
    def __init__(self):
        super().__init__(
            agent_id="inventory_agent",
            name="Inventory Agent",
            department="Inventory",
            description="Handles inventory requests.",
            capabilities=["check_stock"],
        )

    def process(self, task: dict) -> dict:
        return {
            "product": task.get("product"),
            "available_stock": 120,
        }


class MockPurchaseAgent(BaseAgent):
    def __init__(self):
        super().__init__(
            agent_id="purchase_agent",
            name="Purchase Agent",
            department="Purchase",
            description="Handles purchase requests.",
            capabilities=["get_purchases"],
        )

    def process(self, task: dict) -> dict:
        return {
            "total_purchases": 5,
            "operation": task.get("operation"),
        }


class FailingAgent(BaseAgent):
    def __init__(self):
        super().__init__(
            agent_id="inventory_agent",
            name="Inventory Agent",
            department="Inventory",
            description="Simulates an execution failure.",
            capabilities=["test_failure"],
        )

    def process(self, task: dict) -> dict:
        raise RuntimeError("Simulated department failure")


def create_main_agent_system(department_agent):
    registry = AgentRegistry()
    authorization = AgentAuthorization(registry)

    task_manager = TaskManager(registry, authorization)
    message_bus = MessageBus(registry, authorization)

    main_agent = MainAgent(
        registry,
        task_manager,
        message_bus,
    )

    registry.register(main_agent)
    registry.register(department_agent)

    return (
        main_agent,
        department_agent,
        task_manager,
        message_bus,
        registry,
    )


@pytest.fixture
def main_agent_setup():
    return create_main_agent_system(MockInventoryAgent())


def test_main_agent_successful_delegation(main_agent_setup):
    main_agent, inventory_agent, task_manager, message_bus, registry = (
        main_agent_setup
    )

    result = main_agent.run({
        "agent_id": "inventory_agent",
        "description": "Check metal box stock.",
        "payload": {"product": "Metal Box 4M"},
    })

    assert result.status == "completed"
    assert result.data["department_report"]["status"] == "completed"
    assert (
        result.data["department_report"]["result"]["data"]["available_stock"]
        == 120
    )
    assert task_manager.count() == 1


def test_main_agent_sends_assignment_message(main_agent_setup):
    main_agent, inventory_agent, task_manager, message_bus, registry = (
        main_agent_setup
    )

    main_agent.run({
        "agent_id": "inventory_agent",
        "description": "Check stock.",
        "payload": {"product": "Metal Box 4M"},
    })

    messages = message_bus.history(inventory_agent)

    assert len(messages) == 1
    assert messages[0]["message_type"] == "task_assignment"
    assert messages[0]["sender_id"] == "main_agent"
    assert messages[0]["receiver_id"] == "inventory_agent"
    assert messages[0]["correlation_id"] is not None


def test_main_agent_collects_department_result(main_agent_setup):
    main_agent, inventory_agent, task_manager, message_bus, registry = (
        main_agent_setup
    )

    result = main_agent.run({
        "agent_id": "inventory_agent",
        "description": "Check stock.",
        "payload": {"product": "Metal Box 4M"},
    })

    report = result.data["department_report"]

    assert report["agent_id"] == "inventory_agent"
    assert report["agent_name"] == "Inventory Agent"
    assert report["status"] == "completed"
    assert report["result"]["data"]["product"] == "Metal Box 4M"
    assert report["executed_by"] == "inventory_agent"


def test_main_agent_missing_department_agent(main_agent_setup):
    main_agent, inventory_agent, task_manager, message_bus, registry = (
        main_agent_setup
    )

    with pytest.raises(
        ValueError,
        match="Agent not found: unknown_agent",
    ):
        main_agent.delegate_task(
            agent_id="unknown_agent",
            description="Test missing agent.",
            payload={},
        )


@pytest.mark.parametrize(
    "task",
    [
        "invalid request",
        {},
        {"description": "Missing agent ID"},
        {"agent_id": "inventory_agent"},
        {
            "agent_id": "inventory_agent",
            "description": "Invalid payload",
            "payload": "not a dictionary",
        },
    ],
)
def test_main_agent_rejects_invalid_requests(main_agent_setup, task):
    main_agent, inventory_agent, task_manager, message_bus, registry = (
        main_agent_setup
    )

    with pytest.raises(ValueError):
        main_agent.process(task)


def test_main_agent_reports_department_execution_failure(main_agent_setup):
    main_agent, inventory_agent, task_manager, message_bus, registry = (
        main_agent_setup
    )

    registry.unregister("inventory_agent")

    failing_agent = FailingAgent()
    registry.register(failing_agent)

    result = main_agent.process({
        "agent_id": "inventory_agent",
        "description": "Simulate department failure.",
        "payload": {},
    })

    report = result["department_report"]

    assert report["status"] == "failed"
    assert report["error"] == "Simulated department failure"

    failed_tasks = task_manager.list_tasks(
        status="failed",
        actor=main_agent,
    )

    assert len(failed_tasks) == 1


def test_main_agent_successful_purchase_delegation():
    (
        main_agent,
        purchase_agent,
        task_manager,
        message_bus,
        registry,
    ) = create_main_agent_system(MockPurchaseAgent())

    result = main_agent.run({
        "agent_id": "purchase_agent",
        "description": "Retrieve purchase records.",
        "payload": {
            "operation": "get_purchases",
        },
    })

    assert result.status == "completed"

    report = result.data["department_report"]

    assert report["agent_id"] == "purchase_agent"
    assert report["agent_name"] == "Purchase Agent"
    assert report["status"] == "completed"
    assert report["result"]["data"]["total_purchases"] == 5
    assert task_manager.count() == 1


def test_main_agent_sends_purchase_assignment_message():
    (
        main_agent,
        purchase_agent,
        task_manager,
        message_bus,
        registry,
    ) = create_main_agent_system(MockPurchaseAgent())

    main_agent.run({
        "agent_id": "purchase_agent",
        "description": "Retrieve purchase records.",
        "payload": {
            "operation": "get_purchases",
        },
    })

    messages = message_bus.history(purchase_agent)

    assert len(messages) == 1
    assert messages[0]["message_type"] == "task_assignment"
    assert messages[0]["sender_id"] == "main_agent"
    assert messages[0]["receiver_id"] == "purchase_agent"
    assert messages[0]["correlation_id"] is not None