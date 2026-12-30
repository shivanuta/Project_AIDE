
import threading

import pytest

from app.ai.core.base_agent import BaseAgent, AgentResult


class MockAgent(BaseAgent):
    def __init__(self, capabilities=None):
        super().__init__(
            agent_id="test_agent",
            name="Test Agent",
            department="Testing",
            description="Agent used for unit testing.",
            capabilities=(
                ["test", "validation"]
                if capabilities is None
                else capabilities
            ),
        )

    def process(self, task: dict) -> dict:
        return {
            "received": task,
            "message": "Task processed",
        }


class FailingAgent(MockAgent):
    def process(self, task: dict) -> dict:
        raise RuntimeError("Simulated processing failure")


class InvalidResultAgent(MockAgent):
    def process(self, task: dict) -> dict:
        return "invalid result"


class BlockingAgent(MockAgent):
    def __init__(self):
        super().__init__()
        self.started = threading.Event()
        self.release = threading.Event()

    def process(self, task: dict) -> dict:
        self.started.set()
        self.release.wait(timeout=5)
        return {"completed": True}


def test_agent_initialization():
    agent = MockAgent()

    assert agent.agent_id == "test_agent"
    assert agent.name == "Test Agent"
    assert agent.department == "Testing"
    assert agent.status == "idle"


@pytest.mark.parametrize(
    "agent_id, name",
    [
        ("", "Test Agent"),
        ("test_agent", ""),
    ],
)
def test_agent_rejects_empty_required_identity(agent_id, name):
    with pytest.raises(ValueError):
        MockAgentWithIdentity(agent_id, name)


class MockAgentWithIdentity(BaseAgent):
    def __init__(self, agent_id, name):
        super().__init__(
            agent_id=agent_id,
            name=name,
            department="Testing",
            description="Identity validation test",
        )

    def process(self, task: dict) -> dict:
        return {}


def test_agent_successful_execution():
    agent = MockAgent()

    result = agent.run({"operation": "test"})

    assert isinstance(result, AgentResult)
    assert result.status == "completed"
    assert result.data["received"] == {"operation": "test"}
    assert result.error is None
    assert agent.status == "idle"


def test_agent_rejects_non_dictionary_task():
    agent = MockAgent()

    result = agent.run("invalid task")

    assert result.status == "failed"
    assert result.error == "Task must be a dictionary"
    assert agent.status == "error"


def test_agent_handles_processing_exception():
    agent = FailingAgent()

    result = agent.run({})

    assert result.status == "failed"
    assert result.error == "Simulated processing failure"
    assert agent.status == "error"
    assert agent.last_error == "Simulated processing failure"


def test_agent_rejects_invalid_process_result():
    agent = InvalidResultAgent()

    result = agent.run({})

    assert result.status == "failed"
    assert result.error == "Agent process() must return a dictionary"
    assert agent.status == "error"


def test_agent_can_execute_after_previous_failure():
    agent = FailingAgent()

    first_result = agent.run({})

    assert first_result.status == "failed"

    agent.process = lambda task: {"recovered": True}

    second_result = agent.run({})

    assert second_result.status == "completed"
    assert second_result.data == {"recovered": True}
    assert agent.status == "idle"
    assert agent.last_error is None


def test_agent_prevents_concurrent_execution():
    agent = BlockingAgent()

    first_result = {}

    def execute_first_task():
        first_result["result"] = agent.run({"task": 1})

    worker = threading.Thread(target=execute_first_task)
    worker.start()

    try:
        assert agent.started.wait(timeout=2)

        second_result = agent.run({"task": 2})

        assert second_result.status == "failed"
        assert second_result.error == "Agent is busy"
        assert agent.status == "working"

    finally:
        agent.release.set()
        worker.join(timeout=3)

    assert not worker.is_alive()
    assert first_result["result"].status == "completed"
    assert agent.status == "idle"


def test_agent_get_info_contains_execution_state():
    agent = MockAgent()

    agent.run({"operation": "test"})

    info = agent.get_info()

    assert info["agent_id"] == "test_agent"
    assert info["name"] == "Test Agent"
    assert info["status"] == "idle"
    assert info["last_started_at"] is not None
    assert info["last_completed_at"] is not None
    assert info["active_duration_seconds"] is None


def test_agent_result_to_dict():
    result = AgentResult(
        agent_id="test_agent",
        status="completed",
        message="Success",
        data={"value": 100},
    )

    result_dict = result.to_dict()

    assert result_dict["agent_id"] == "test_agent"
    assert result_dict["status"] == "completed"
    assert result_dict["data"] == {"value": 100}
    assert "completed_at" in result_dict


def test_agent_result_data_isolated_from_original_task():
    agent = MockAgent()
    task = {"details": {"value": 100}}

    result = agent.run(task)

    result.data["received"]["details"]["value"] = 999

    assert task["details"]["value"] == 100


def test_agent_process_receives_isolated_task():
    agent = MockAgent()
    task = {"details": {"value": 100}}

    agent.process = lambda data: (
        data["details"].update(value=999) or {"success": True}
    )

    result = agent.run(task)

    assert result.status == "completed"
    assert task["details"]["value"] == 100


def test_agent_result_data_is_isolated():
    agent = MockAgent()
    result = agent.run({"operation": "test"})

    result.data["received"]["operation"] = "modified"

    assert result.data["received"]["operation"] == "modified"


def test_agent_capabilities_are_isolated():
    capabilities = ["read", "validate"]

    agent = MockAgent(capabilities=capabilities)

    info = agent.get_info()
    info["capabilities"].append("delete")

    assert "delete" not in agent.get_info()["capabilities"]


@pytest.mark.parametrize(
    "attribute,value",
    [
        ("agent_id", "fake_agent"),
        ("department", "Fake Department"),
        ("capabilities", ("delete",)),
    ],
)
def test_agent_identity_fields_are_immutable(attribute, value):
    agent = MockAgent()

    with pytest.raises(AttributeError):
        setattr(agent, attribute, value)


def test_agent_capabilities_cannot_be_modified():
    agent = MockAgent()

    with pytest.raises(AttributeError):
        agent.capabilities.append("delete")