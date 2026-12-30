
import threading
import time

import pytest

from app.ai.core.agent_registry import AgentRegistry
from app.ai.core.base_agent import BaseAgent
from app.ai.core.agent_authorization import AgentAuthorization
from app.ai.core.task_manager import TaskManager


class MockAgent(BaseAgent):
    def __init__(self, agent_id="inventory_agent"):
        super().__init__(
            agent_id=agent_id,
            name="Test Agent",
            department="Testing",
            description="Task manager test agent",
            capabilities=["testing"],
        )

    def process(self, task):
        return {"received": task, "success": True}


class FailingAgent(MockAgent):
    def process(self, task):
        raise RuntimeError("Simulated task failure")


class BlockingAgent(MockAgent):
    def __init__(self):
        super().__init__()
        self.started = threading.Event()
        self.release = threading.Event()

    def process(self, task):
        self.started.set()
        self.release.wait(timeout=5)
        return {"success": True}


@pytest.fixture
def task_system():
    registry = AgentRegistry()

    main_agent = MockAgent("main_agent")
    inventory_agent = MockAgent("inventory_agent")

    registry.register(main_agent)
    registry.register(inventory_agent)

    authorization = AgentAuthorization(registry)
    manager = TaskManager(registry, authorization)

    return registry, manager, inventory_agent, main_agent


def create_task(
    manager,
    main_agent,
    description="Test task",
    payload=None,
    timeout=300,
):
    return manager.create_task(
        "inventory_agent",
        description,
        {} if payload is None else payload,
        timeout_seconds=timeout,
        actor=main_agent,
    )


def execute_task(manager, task, main_agent):
    return manager.execute_task(
        task.task_id,
        actor=main_agent,
    )


def test_create_task(task_system):
    _, manager, _, main_agent = task_system

    task = create_task(
        manager,
        main_agent,
        "Test task",
        {"operation": "test"},
    )

    assert task.agent_id == "inventory_agent"
    assert task.created_by == "main_agent"
    assert task.description == "Test task"
    assert task.status == "pending"
    assert manager.count() == 1


@pytest.mark.parametrize(
    "description,payload,timeout",
    [
        ("", {}, 300),
        ("   ", {}, 300),
        ("Test", "invalid", 300),
        ("Test", {}, 0),
        ("Test", {}, -1),
        ("Test", {}, True),
        ("Test", {}, "invalid"),
        ("Test", {}, float("nan")),
        ("Test", {}, float("inf")),
        ("Test", {}, -float("inf")),
    ],
)
def test_create_task_rejects_invalid_input(
    task_system,
    description,
    payload,
    timeout,
):
    _, manager, _, main_agent = task_system

    with pytest.raises(ValueError):
        manager.create_task(
            "inventory_agent",
            description,
            payload,
            timeout_seconds=timeout,
            actor=main_agent,
        )


def test_create_task_rejects_missing_agent(task_system):
    _, manager, _, main_agent = task_system

    with pytest.raises(KeyError):
        manager.create_task(
            "missing_agent",
            "Test task",
            {},
            actor=main_agent,
        )


def test_execute_task_successfully(task_system):
    _, manager, _, main_agent = task_system

    task = create_task(
        manager,
        main_agent,
        "Successful task",
        {"value": 100},
    )

    result = execute_task(manager, task, main_agent)

    assert result["status"] == "completed"
    assert result["result"]["status"] == "completed"
    assert result["error"] is None
    assert result["started_at"] is not None
    assert result["completed_at"] is not None


def test_execute_task_failure(task_system):
    registry, manager, _, main_agent = task_system

    registry.unregister("inventory_agent")

    failing_agent = FailingAgent()
    registry.register(failing_agent)

    task = create_task(manager, main_agent, "Failing task")

    result = execute_task(manager, task, main_agent)

    assert result["status"] == "failed"
    assert result["error"] == "Simulated task failure"


def test_execute_task_rejects_duplicate_execution(task_system):
    _, manager, _, main_agent = task_system

    task = create_task(manager, main_agent)

    execute_task(manager, task, main_agent)

    with pytest.raises(ValueError):
        execute_task(manager, task, main_agent)


def test_execute_task_rejects_unknown_task(task_system):
    _, manager, _, main_agent = task_system

    with pytest.raises(KeyError):
        manager.execute_task(
            "unknown_task",
            actor=main_agent,
        )


def test_get_task(task_system):
    _, manager, _, main_agent = task_system

    task = create_task(manager, main_agent, "Retrieve task")

    result = manager.get_task(
        task.task_id,
        actor=main_agent,
    )

    assert result["task_id"] == task.task_id
    assert result["status"] == "pending"


def test_list_tasks(task_system):
    _, manager, _, main_agent = task_system

    first = create_task(manager, main_agent, "Task 1")
    second = create_task(manager, main_agent, "Task 2")

    tasks = manager.list_tasks(actor=main_agent)

    assert len(tasks) == 2
    assert tasks[0]["task_id"] == first.task_id
    assert tasks[1]["task_id"] == second.task_id


def test_list_tasks_filters_by_status(task_system):
    _, manager, _, main_agent = task_system

    first = create_task(manager, main_agent, "Task 1")
    create_task(manager, main_agent, "Task 2")

    execute_task(manager, first, main_agent)

    completed = manager.list_tasks(
        status="completed",
        actor=main_agent,
    )

    pending = manager.list_tasks(
        status="pending",
        actor=main_agent,
    )

    assert len(completed) == 1
    assert len(pending) == 1


def test_task_timeout_detection(task_system):
    _, manager, _, main_agent = task_system

    task = create_task(
        manager,
        main_agent,
        "Overdue task",
        timeout=0.01,
    )

    with manager._lock:
        stored_task = manager._tasks[task.task_id]
        stored_task.status = "running"
        stored_task.started_at = stored_task.created_at

    time.sleep(0.03)

    overdue = manager.get_overdue_tasks(actor=main_agent)

    assert len(overdue) == 1
    assert overdue[0]["task_id"] == task.task_id
    assert overdue[0]["is_overdue"] is True


def test_get_overdue_tasks_excludes_completed_tasks(task_system):
    _, manager, _, main_agent = task_system

    task = create_task(
        manager,
        main_agent,
        "Completed task",
        timeout=0.01,
    )

    execute_task(manager, task, main_agent)

    assert manager.get_overdue_tasks(actor=main_agent) == []


def test_concurrent_duplicate_execution(task_system):
    registry, manager, _, main_agent = task_system

    blocking_agent = BlockingAgent()

    registry.unregister("inventory_agent")
    registry.register(blocking_agent)

    task = create_task(manager, main_agent, "Concurrent task")

    results = {}

    worker = threading.Thread(
        target=lambda: results.setdefault(
            "first",
            execute_task(manager, task, main_agent),
        )
    )

    worker.start()

    try:
        assert blocking_agent.started.wait(timeout=2)

        with pytest.raises(ValueError):
            execute_task(manager, task, main_agent)

    finally:
        blocking_agent.release.set()
        worker.join(timeout=3)

    assert not worker.is_alive()
    assert results["first"]["status"] == "completed"


def test_task_count(task_system):
    _, manager, _, main_agent = task_system

    create_task(manager, main_agent, "Task 1")
    create_task(manager, main_agent, "Task 2")

    assert manager.count() == 2


def test_create_task_payload_is_isolated(task_system):
    _, manager, _, main_agent = task_system

    payload = {"details": {"quantity": 10}}

    task = create_task(
        manager,
        main_agent,
        "Payload isolation",
        payload,
    )

    payload["details"]["quantity"] = 999

    result = execute_task(manager, task, main_agent)

    assert (
        result["result"]["data"]["received"]["details"]["quantity"]
        == 10
    )


def test_get_task_returns_isolated_snapshot(task_system):
    _, manager, _, main_agent = task_system

    task = create_task(
        manager,
        main_agent,
        "Snapshot isolation",
        {"value": 100},
    )

    snapshot = manager.get_task(
        task.task_id,
        actor=main_agent,
    )

    snapshot["payload"]["value"] = 999

    current = manager.get_task(
        task.task_id,
        actor=main_agent,
    )

    assert current["payload"]["value"] == 100


def test_supervisor_cannot_create_task(task_system):
    registry, manager, _, _ = task_system

    supervisor = MockAgent("supervisor_agent")
    registry.register(supervisor)

    with pytest.raises(PermissionError):
        manager.create_task(
            "inventory_agent",
            "Unauthorized task",
            {},
            actor=supervisor,
        )

    assert manager.count() == 0


def test_department_agent_cannot_create_task(task_system):
    _, manager, agent, _ = task_system

    with pytest.raises(PermissionError):
        manager.create_task(
            "inventory_agent",
            "Unauthorized task",
            {},
            actor=agent,
        )


def test_unregistered_actor_cannot_execute_task(task_system):
    _, manager, _, main_agent = task_system

    task = create_task(manager, main_agent, "Identity test")

    fake_main = MockAgent("main_agent")

    with pytest.raises(PermissionError):
        execute_task(manager, task, fake_main)

    assert manager.get_task(
        task.task_id,
        actor=main_agent,
    )["status"] == "pending"


def test_supervisor_can_read_but_cannot_execute(task_system):
    registry, manager, _, main_agent = task_system

    supervisor = MockAgent("supervisor_agent")
    registry.register(supervisor)

    task = create_task(manager, main_agent, "Supervisor test")

    assert manager.get_task(
        task.task_id,
        actor=supervisor,
    )["status"] == "pending"

    with pytest.raises(PermissionError):
        execute_task(manager, task, supervisor)


def test_department_agent_can_read_own_task(task_system):
    _, manager, agent, main_agent = task_system

    task = create_task(
        manager,
        main_agent,
        "Inventory private task",
    )

    result = manager.get_task(
        task.task_id,
        actor=agent,
    )

    assert result["task_id"] == task.task_id
    assert result["agent_id"] == "inventory_agent"


def test_department_agent_list_tasks_returns_only_own_tasks(task_system):
    registry, manager, agent, main_agent = task_system

    inventory_task = create_task(
        manager,
        main_agent,
        "Inventory task",
    )

    sales_agent = MockAgent("sales_agent")
    registry.register(sales_agent)

    manager.create_task(
        "sales_agent",
        "Sales private task",
        {},
        actor=main_agent,
    )

    tasks = manager.list_tasks(actor=agent)

    assert len(tasks) == 1
    assert tasks[0]["task_id"] == inventory_task.task_id
    assert all(
        task["agent_id"] == "inventory_agent"
        for task in tasks
    )


def test_department_agent_cannot_read_another_agent_task(task_system):
    registry, manager, agent, main_agent = task_system

    sales_agent = MockAgent("sales_agent")
    registry.register(sales_agent)

    sales_task = manager.create_task(
        "sales_agent",
        "Private sales task",
        {},
        actor=main_agent,
    )

    with pytest.raises(PermissionError):
        manager.get_task(
            sales_task.task_id,
            actor=agent,
        )


def test_department_agent_cannot_read_all_tasks(task_system):
    registry, manager, agent, main_agent = task_system

    sales_agent = MockAgent("sales_agent")
    registry.register(sales_agent)

    sales_task = manager.create_task(
        "sales_agent",
        "Private sales task",
        {},
        actor=main_agent,
    )

    inventory_tasks = manager.list_tasks(actor=agent)

    assert all(
        task["task_id"] != sales_task.task_id
        for task in inventory_tasks
    )


def test_authorization_registry_must_match():
    registry_one = AgentRegistry()
    registry_two = AgentRegistry()

    authorization = AgentAuthorization(registry_one)

    with pytest.raises(ValueError):
        TaskManager(registry_two, authorization)
def test_create_task_returns_isolated_record(task_system):
    _, manager, _, main_agent = task_system

    task = create_task(
        manager,
        main_agent,
        "Record isolation",
        {"value": 100},
    )

    task.status = "completed"
    task.created_by = "fake_agent"
    task.payload["value"] = 999

    stored = manager.get_task(
        task.task_id,
        actor=main_agent,
    )

    assert stored["status"] == "pending"
    assert stored["created_by"] == "main_agent"
    assert stored["payload"]["value"] == 100