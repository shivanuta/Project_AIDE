
import threading

from app.ai.core.base_agent import BaseAgent
from app.ai.core.agent_registry import AgentRegistry
from app.ai.core.agent_authorization import AgentAuthorization
from app.ai.core.task_manager import TaskManager
from app.ai.communication.message_bus import MessageBus
from app.ai.agents.main_agent import MainAgent
from app.ai.agents.supervisor_agent import SupervisorAgent
from app.ai.monitoring.incident_manager import list_incidents


def create_supervisor_system():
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

    supervisor = SupervisorAgent(
        registry,
        task_manager,
        message_bus,
    )
    registry.register(supervisor)

    return registry, task_manager, message_bus, supervisor, main_agent


class RecoverableTestAgent(BaseAgent):
    def __init__(self):
        super().__init__(
            agent_id="recoverable_test_agent",
            name="Recoverable Test Agent",
            department="Testing",
            description="Agent used to test incident recovery.",
            capabilities=["test_recovery"],
        )

        self.should_fail = True
        self.block_execution = False
        self.started = threading.Event()
        self.release = threading.Event()

    def process(self, task: dict) -> dict:
        if self.block_execution:
            self.started.set()
            self.release.wait(timeout=5)

        if self.should_fail:
            raise RuntimeError("Simulated agent failure")

        return {"status": "recovered"}


def test_critical_incident_alerts_main_agent(incident_db):
    (
        registry,
        task_manager,
        message_bus,
        supervisor,
        main_agent,
    ) = create_supervisor_system()

    issues = [
        {
            "type": "agent_stuck",
            "agent_id": "inventory_agent",
            "message": "Inventory Agent is critically stuck.",
            "severity": "CRITICAL",
        }
    ]

    incidents = supervisor.record_issues(issues)
    alert_sent = supervisor.escalate_issues(incidents)

    messages = message_bus.receive(main_agent)

    assert alert_sent is True
    assert len(messages) == 1

    alert = messages[0]

    assert alert["message_type"] == "supervisor_alert"
    assert alert["sender_id"] == "supervisor_agent"

    issue = alert["content"]["issues"][0]

    assert issue["severity"] == "CRITICAL"
    assert issue["agent_id"] == "inventory_agent"
    assert issue["incident_action"] == "created"


def test_severity_escalation_alerts_main_agent(incident_db):
    (
        registry,
        task_manager,
        message_bus,
        supervisor,
        main_agent,
    ) = create_supervisor_system()

    high_issue = {
        "type": "agent_error",
        "agent_id": "inventory_agent",
        "message": "Inventory Agent reported an error.",
        "severity": "HIGH",
    }

    first = supervisor.record_issues([high_issue])

    assert supervisor.escalate_issues(first) is True

    first_messages = message_bus.receive(main_agent)
    assert len(first_messages) == 1

    critical_issue = {
        "type": "agent_error",
        "agent_id": "inventory_agent",
        "message": "Inventory Agent failure became critical.",
        "severity": "CRITICAL",
    }

    second = supervisor.record_issues([critical_issue])

    assert second[0]["action"] == "severity_escalated"
    assert supervisor.escalate_issues(second) is True

    second_messages = message_bus.receive(main_agent)

    assert len(second_messages) == 1

    alert_issue = second_messages[0]["content"]["issues"][0]

    assert alert_issue["severity"] == "CRITICAL"
    assert alert_issue["incident_action"] == "severity_escalated"


def test_updated_incident_does_not_send_duplicate_alert(incident_db):
    (
        registry,
        task_manager,
        message_bus,
        supervisor,
        main_agent,
    ) = create_supervisor_system()

    issue = {
        "type": "agent_error",
        "agent_id": "inventory_agent",
        "message": "Inventory Agent reported an error.",
        "severity": "HIGH",
    }

    first = supervisor.record_issues([issue])

    assert supervisor.escalate_issues(first) is True

    message_bus.receive(main_agent)

    second = supervisor.record_issues([issue])

    assert second[0]["action"] == "updated"
    assert supervisor.escalate_issues(second) is False

    assert message_bus.receive(main_agent) == []


def test_escalation_without_main_agent(incident_db):
    registry = AgentRegistry()
    authorization = AgentAuthorization(registry)

    task_manager = TaskManager(registry, authorization)
    message_bus = MessageBus(registry, authorization)

    supervisor = SupervisorAgent(
        registry,
        task_manager,
        message_bus,
    )
    registry.register(supervisor)

    issue = {
        "type": "agent_stuck",
        "agent_id": "inventory_agent",
        "message": "Critical agent failure.",
        "severity": "CRITICAL",
    }

    incidents = supervisor.record_issues(issues=[issue])

    assert supervisor.escalate_issues(incidents) is False


def test_agent_recovery_resolves_previous_error_incident(
    incident_db,
):
    (
        registry,
        task_manager,
        message_bus,
        supervisor,
        main_agent,
    ) = create_supervisor_system()

    agent = RecoverableTestAgent()
    registry.register(agent)

    failed_result = agent.run({})
    assert failed_result.status == "failed"

    issues = supervisor.check_agents()["issues"]
    recorded = supervisor.record_issues(issues)

    assert len(recorded) == 1

    incident_id = recorded[0]["incident_id"]

    agent.should_fail = False

    recovered_result = agent.run({})
    assert recovered_result.status == "completed"
    assert agent.status == "idle"

    resolved = supervisor.resolve_recovered_agent_incidents()

    assert any(
        item["incident_id"] == incident_id
        for item in resolved
    )

    incidents = list_incidents(
        actor=supervisor,
        authorization=supervisor.authorization,
    )

    incident = next(
        item for item in incidents
        if item["incident_id"] == incident_id
    )

    assert incident["status"] == "RESOLVED"


def test_agent_working_does_not_resolve_error_incident(
    incident_db,
):
    (
        registry,
        task_manager,
        message_bus,
        supervisor,
        main_agent,
    ) = create_supervisor_system()

    agent = RecoverableTestAgent()
    registry.register(agent)

    agent.run({})

    issues = supervisor.check_agents()["issues"]
    recorded = supervisor.record_issues(issues)

    incident_id = recorded[0]["incident_id"]

    agent.should_fail = False
    agent.block_execution = True

    worker = threading.Thread(
        target=agent.run,
        args=({},),
    )

    worker.start()

    try:
        assert agent.started.wait(timeout=2)
        assert agent.status == "working"

        resolved = supervisor.resolve_recovered_agent_incidents()

        assert not any(
            item["incident_id"] == incident_id
            for item in resolved
        )

    finally:
        agent.release.set()
        worker.join(timeout=3)

    assert not worker.is_alive()

    incidents = list_incidents(
        actor=supervisor,
        authorization=supervisor.authorization,
    )

    incident = next(
        item for item in incidents
        if item["incident_id"] == incident_id
    )

    assert incident["status"] != "RESOLVED"


def test_agent_still_in_error_does_not_resolve_incident(
    incident_db,
):
    (
        registry,
        task_manager,
        message_bus,
        supervisor,
        main_agent,
    ) = create_supervisor_system()

    agent = RecoverableTestAgent()
    registry.register(agent)

    agent.run({})

    issues = supervisor.check_agents()["issues"]
    recorded = supervisor.record_issues(issues)

    incident_id = recorded[0]["incident_id"]

    resolved = supervisor.resolve_recovered_agent_incidents()

    assert not any(
        item["incident_id"] == incident_id
        for item in resolved
    )

    incidents = list_incidents(
        actor=supervisor,
        authorization=supervisor.authorization,
    )

    incident = next(
        item for item in incidents
        if item["incident_id"] == incident_id
    )

    assert incident["status"] == "OPEN"


def test_supervisor_process_detects_failure_and_confirms_recovery(
    incident_db,
):
    (
        registry,
        task_manager,
        message_bus,
        supervisor,
        main_agent,
    ) = create_supervisor_system()

    agent = RecoverableTestAgent()
    registry.register(agent)

    # Cycle 1: Agent fails.
    failed_result = agent.run({})
    assert failed_result.status == "failed"

    first_report = supervisor.run({})
    first_data = first_report.to_dict()["data"]

    assert first_data["health_status"] == "warning"
    assert len(first_data["incidents_recorded"]) == 1
    assert first_data["alert_sent"] is True

    incident_id = (
        first_data["incidents_recorded"][0]["incident_id"]
    )

    # Cycle 2: Agent successfully recovers.
    agent.should_fail = False

    recovered_result = agent.run({})
    assert recovered_result.status == "completed"

    second_report = supervisor.run({})
    second_data = second_report.to_dict()["data"]

    assert second_data["health_status"] == "healthy"
    assert second_data["issues"] == []
    assert second_data["alert_sent"] is False

    resolved = second_data["resolved_incidents"]

    assert any(
        item["incident_id"] == incident_id
        and item["status"] == "RESOLVED"
        for item in resolved
    )

    incidents = list_incidents(
        actor=supervisor,
        authorization=supervisor.authorization,
    )

    incident = next(
        item for item in incidents
        if item["incident_id"] == incident_id
    )

    assert incident["status"] == "RESOLVED"