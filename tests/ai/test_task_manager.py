
import threading
import time

import pytest

from app.ai.core.agent_registry import AgentRegistry
from app.ai.core.base_agent import BaseAgent
from app.ai.core.task_manager import TaskManager


class MockAgent(BaseAgent):
    def __init__(self, agent_id="test_agent"):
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
    task_manager = TaskManager(registry)

    agent = MockAgent()
    registry.register(agent)

    return registry, task_manager, agent


def test_create_task(task_system):
    registry, manager, agent = task_system

    task = manager.create_task(
        agent_id="test_agent",
        description="Test task",
        payload={"operation": "test"},
    )

    assert task.agent_id == "test_agent"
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
    ],
)
def test_create_task_rejects_invalid_input(
    task_system, description, payload, timeout
):
    registry, manager, agent = task_system

    with pytest.raises(ValueError):
        manager.create_task(
            "test_agent",
            description,
            payload,
            timeout_seconds=timeout,
        )


def test_create_task_rejects_missing_agent(task_system):
    registry, manager, agent = task_system

    with pytest.raises(KeyError):
        manager.create_task(
            "missing_agent",
            "Test task",
            {},
        )


def test_execute_task_successfully(task_system):
    registry, manager, agent = task_system

    task = manager.create_task(
        "test_agent",
        "Successful task",
        {"value": 100},
    )

    result = manager.execute_task(task.task_id)

    assert result["status"] == "completed"
    assert result["result"]["status"] == "completed"
    assert result["error"] is None
    assert result["started_at"] is not None
    assert result["completed_at"] is not None


def test_execute_task_failure(task_system):
    registry, manager, agent = task_system

    registry.unregister("test_agent")
    failing_agent = FailingAgent()
    registry.register(failing_agent)

    task = manager.create_task(
        "test_agent",
        "Failing task",
        {},
    )

    result = manager.execute_task(task.task_id)

    assert result["status"] == "failed"
    assert result["error"] == "Simulated task failure"


def test_execute_task_rejects_duplicate_execution(task_system):
    registry, manager, agent = task_system

    task = manager.create_task(
        "test_agent",
        "Test task",
        {},
    )

    manager.execute_task(task.task_id)

    with pytest.raises(ValueError):
        manager.execute_task(task.task_id)


def test_execute_task_rejects_unknown_task(task_system):
    registry, manager, agent = task_system

    with pytest.raises(KeyError):
        manager.execute_task("unknown_task")


def test_get_task(task_system):
    registry, manager, agent = task_system

    task = manager.create_task(
        "test_agent",
        "Retrieve task",
        {},
    )

    result = manager.get_task(task.task_id)

    assert result["task_id"] == task.task_id
    assert result["status"] == "pending"


def test_list_tasks(task_system):
    registry, manager, agent = task_system

    first = manager.create_task("test_agent", "Task 1", {})
    second = manager.create_task("test_agent", "Task 2", {})

    tasks = manager.list_tasks()

    assert len(tasks) == 2
    assert tasks[0]["task_id"] == first.task_id
    assert tasks[1]["task_id"] == second.task_id


def test_list_tasks_filters_by_status(task_system):
    registry, manager, agent = task_system

    first = manager.create_task("test_agent", "Task 1", {})
    manager.create_task("test_agent", "Task 2", {})

    manager.execute_task(first.task_id)

    completed = manager.list_tasks(status="completed")
    pending = manager.list_tasks(status="pending")

    assert len(completed) == 1
    assert len(pending) == 1


def test_task_timeout_detection(task_system):
    registry, manager, agent = task_system

    task = manager.create_task(
        "test_agent",
        "Overdue task",
        {},
        timeout_seconds=0.01,
    )

    with manager._lock:
        task.status = "running"
        task.started_at = (
            task.created_at
        )

    time.sleep(0.03)

    overdue = manager.get_overdue_tasks()

    assert len(overdue) == 1
    assert overdue[0]["task_id"] == task.task_id
    assert overdue[0]["is_overdue"] is True


def test_get_overdue_tasks_excludes_completed_tasks(task_system):
    registry, manager, agent = task_system

    task = manager.create_task(
        "test_agent",
        "Completed task",
        {},
        timeout_seconds=0.01,
    )

    manager.execute_task(task.task_id)

    assert manager.get_overdue_tasks() == []


def test_concurrent_duplicate_execution(task_system):
    registry, manager, agent = task_system

    blocking_agent = BlockingAgent()
    registry.unregister("test_agent")
    registry.register(blocking_agent)

    task = manager.create_task(
        "test_agent",
        "Concurrent task",
        {},
    )

    results = {}

    worker = threading.Thread(
        target=lambda: results.setdefault(
            "first",
            manager.execute_task(task.task_id),
        )
    )

    worker.start()

    try:
        assert blocking_agent.started.wait(timeout=2)

        with pytest.raises(ValueError):
            manager.execute_task(task.task_id)

    finally:
        blocking_agent.release.set()
        worker.join(timeout=3)

    assert not worker.is_alive()
    assert results["first"]["status"] == "completed"


def test_task_count(task_system):
    registry, manager, agent = task_system

    manager.create_task("test_agent", "Task 1", {})
    manager.create_task("test_agent", "Task 2", {})

    assert manager.count() == 2
@pytest.mark.parametrize("timeout", [float("nan"), float("inf"), -float("inf")])
def test_create_task_rejects_non_finite_timeout(task_system, timeout):
    registry, manager, agent = task_system

    with pytest.raises(ValueError):
        manager.create_task(
            "test_agent",
            "Invalid timeout",
            {},
            timeout_seconds=timeout,
        )


def test_create_task_payload_is_isolated(task_system):
    registry, manager, agent = task_system

    payload = {"details": {"quantity": 10}}

    task = manager.create_task(
        "test_agent",
        "Payload isolation",
        payload,
    )

    payload["details"]["quantity"] = 999

    result = manager.execute_task(task.task_id)

    assert result["result"]["data"]["received"]["details"]["quantity"] == 10


def test_get_task_returns_isolated_snapshot(task_system):
    registry, manager, agent = task_system

    task = manager.create_task(
        "test_agent",
        "Snapshot isolation",
        {"value": 100},
    )

    snapshot = manager.get_task(task.task_id)
    snapshot["payload"]["value"] = 999

    current = manager.get_task(task.task_id)

    assert current["payload"]["value"] == 100
@pytest.mark.parametrize(
    "timeout",
    [float("nan"), float("inf"), -float("inf")],
)
def test_create_task_rejects_non_finite_timeout(
    task_system, timeout
):
    registry, manager, agent = task_system

    with pytest.raises(ValueError):
        manager.create_task(
            "test_agent",
            "Invalid timeout",
            {},
            timeout_seconds=timeout,
        )


def test_create_task_payload_is_isolated(task_system):
    registry, manager, agent = task_system

    payload = {"details": {"quantity": 10}}

    task = manager.create_task(
        "test_agent",
        "Payload isolation",
        payload,
    )

    payload["details"]["quantity"] = 999

    result = manager.execute_task(task.task_id)

    assert (
        result["result"]["data"]["received"]["details"]["quantity"]
        == 10
    )


def test_get_task_returns_isolated_snapshot(task_system):
    registry, manager, agent = task_system

    task = manager.create_task(
        "test_agent",
        "Snapshot isolation",
        {"value": 100},
    )

    snapshot = manager.get_task(task.task_id)
    snapshot["payload"]["value"] = 999

    current = manager.get_task(task.task_id)

    assert current["payload"]["value"] == 100