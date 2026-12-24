
from app.ai.core.agent_registry import AgentRegistry
from app.ai.core.agent_authorization import AgentAuthorization
from app.ai.core.task_manager import TaskManager
from app.ai.communication.message_bus import MessageBus
from app.ai.agents.main_agent import MainAgent
from app.ai.agents.supervisor_agent import SupervisorAgent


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

    incidents = supervisor.record_issues([issue])

    assert supervisor.escalate_issues(incidents) is False
