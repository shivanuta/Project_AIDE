
import pytest
import threading

from concurrent.futures import ThreadPoolExecutor
from app.ai.core.agent_registry import AgentRegistry
from app.ai.core.agent_authorization import AgentAuthorization
from app.ai.core.task_manager import TaskManager
from app.ai.communication.message_bus import MessageBus
from app.ai.agents.supervisor_agent import SupervisorAgent
from app.ai.agents.inventory_agent import InventoryAgent

from app.ai.monitoring.incident_manager import (
    record_incident,
    list_incidents,
    acknowledge_incident,
    resolve_incident,
)


@pytest.fixture
def incident_system(incident_db):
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

    inventory = InventoryAgent()
    registry.register(inventory)

    return registry, authorization, supervisor, inventory


def record(actor, authorization, **kwargs):
    return record_incident(
        **kwargs,
        actor=actor,
        authorization=authorization,
    )


def listing(actor, authorization, status=None):
    return list_incidents(
        status=status,
        actor=actor,
        authorization=authorization,
    )


def test_create_incident(incident_system):
    _, authorization, supervisor, _ = incident_system

    result = record(
        supervisor,
        authorization,
        agent_id="test_agent",
        incident_type="agent_error",
        description="Simulated agent failure",
        severity="HIGH",
    )

    incidents = listing(supervisor, authorization, "OPEN")

    assert result["action"] == "created"
    assert len(incidents) == 1
    assert incidents[0]["severity"] == "HIGH"
    assert incidents[0]["occurrence_count"] == 1


def test_duplicate_incident_updates_occurrence_count(incident_system):
    _, authorization, supervisor, _ = incident_system

    first = record(
        supervisor,
        authorization,
        agent_id="test_agent",
        incident_type="agent_error",
        description="Simulated failure",
        severity="HIGH",
    )

    second = record(
        supervisor,
        authorization,
        agent_id="test_agent",
        incident_type="agent_error",
        description="Simulated failure again",
        severity="HIGH",
    )

    incidents = listing(supervisor, authorization, "OPEN")

    assert first["incident_id"] == second["incident_id"]
    assert second["action"] == "updated"
    assert len(incidents) == 1
    assert incidents[0]["occurrence_count"] == 2


def test_incident_severity_escalation(incident_system):
    _, authorization, supervisor, _ = incident_system

    first = record(
        supervisor,
        authorization,
        agent_id="test_agent",
        incident_type="agent_error",
        description="Initial failure",
        severity="HIGH",
    )

    second = record(
        supervisor,
        authorization,
        agent_id="test_agent",
        incident_type="agent_error",
        description="Failure became critical",
        severity="CRITICAL",
    )

    incidents = listing(supervisor, authorization, "OPEN")

    assert first["incident_id"] == second["incident_id"]
    assert second["action"] == "severity_escalated"
    assert incidents[0]["severity"] == "CRITICAL"


def test_incident_severity_cannot_be_downgraded(incident_system):
    _, authorization, supervisor, _ = incident_system

    record(
        supervisor,
        authorization,
        agent_id="test_agent",
        incident_type="agent_error",
        description="Critical failure",
        severity="CRITICAL",
    )

    result = record(
        supervisor,
        authorization,
        agent_id="test_agent",
        incident_type="agent_error",
        description="Failure detected again",
        severity="HIGH",
    )

    incidents = listing(supervisor, authorization, "OPEN")

    assert result["action"] == "updated"
    assert incidents[0]["severity"] == "CRITICAL"


def test_acknowledge_incident(incident_system):
    _, authorization, supervisor, _ = incident_system

    created = record(
        supervisor,
        authorization,
        agent_id="test_agent",
        incident_type="agent_error",
        description="Test acknowledgement",
        severity="HIGH",
    )

    result = acknowledge_incident(
        created["incident_id"],
        actor=supervisor,
        authorization=authorization,
    )

    assert result["status"] == "ACKNOWLEDGED"
    assert listing(supervisor, authorization, "OPEN") == []
    assert len(listing(supervisor, authorization, "ACKNOWLEDGED")) == 1


def test_resolve_incident(incident_system):
    _, authorization, supervisor, _ = incident_system

    created = record(
        supervisor,
        authorization,
        agent_id="test_agent",
        incident_type="agent_error",
        description="Test resolution",
        severity="HIGH",
    )

    result = resolve_incident(
        created["incident_id"],
        actor=supervisor,
        authorization=authorization,
    )

    assert result["status"] == "RESOLVED"
    assert listing(supervisor, authorization, "OPEN") == []
    assert len(listing(supervisor, authorization, "RESOLVED")) == 1


def test_invalid_severity_is_rejected(incident_system):
    _, authorization, supervisor, _ = incident_system

    with pytest.raises(ValueError):
        record(
            supervisor,
            authorization,
            agent_id="test_agent",
            incident_type="agent_error",
            description="Invalid severity test",
            severity="URGENT",
        )


def test_empty_incident_details_are_rejected(incident_system):
    _, authorization, supervisor, _ = incident_system

    with pytest.raises(ValueError):
        record(
            supervisor,
            authorization,
            agent_id="",
            incident_type="agent_error",
            description="Invalid agent",
            severity="HIGH",
        )


def test_department_agent_cannot_record_incident(incident_system):
    _, authorization, _, inventory = incident_system

    with pytest.raises(PermissionError):
        record(
            inventory,
            authorization,
            agent_id="test_agent",
            incident_type="agent_error",
            description="Unauthorized incident",
        )


def test_department_agent_cannot_list_incidents(incident_system):
    _, authorization, _, inventory = incident_system

    with pytest.raises(PermissionError):
        listing(inventory, authorization)


def test_department_agent_cannot_acknowledge_incident(incident_system):
    _, authorization, supervisor, inventory = incident_system

    created = record(
        supervisor,
        authorization,
        agent_id="test_agent",
        incident_type="agent_error",
        description="Test incident",
    )

    with pytest.raises(PermissionError):
        acknowledge_incident(
            created["incident_id"],
            actor=inventory,
            authorization=authorization,
        )


def test_department_agent_cannot_resolve_incident(incident_system):
    _, authorization, supervisor, inventory = incident_system

    created = record(
        supervisor,
        authorization,
        agent_id="test_agent",
        incident_type="agent_error",
        description="Test incident",
    )

    with pytest.raises(PermissionError):
        resolve_incident(
            created["incident_id"],
            actor=inventory,
            authorization=authorization,
        )


def test_unregistered_actor_is_rejected(incident_system):
    _, authorization, _, _ = incident_system

    unregistered = InventoryAgent()

    with pytest.raises(PermissionError):
        record(
            unregistered,
            authorization,
            agent_id="test_agent",
            incident_type="agent_error",
            description="Unregistered actor",
        )


def test_wrong_registry_authorization_is_rejected(incident_system):
    _, _, supervisor, _ = incident_system

    another_registry = AgentRegistry()
    another_authorization = AgentAuthorization(another_registry)

    with pytest.raises(PermissionError):
        record(
            supervisor,
            another_authorization,
            agent_id="test_agent",
            incident_type="agent_error",
            description="Wrong authorization registry",
        )


def test_incident_functions_require_explicit_actor_and_authorization():
    with pytest.raises(TypeError):
        record_incident(
            agent_id="test_agent",
            incident_type="agent_error",
            description="Missing actor",
        )

    with pytest.raises(TypeError):
        list_incidents()

    with pytest.raises(TypeError):
        acknowledge_incident("incident-id")

    with pytest.raises(TypeError):
        resolve_incident("incident-id")
def test_concurrent_duplicate_incidents_create_only_one(
    incident_system,
):
    _, authorization, supervisor, _ = incident_system

    workers = 8
    barrier = threading.Barrier(workers)

    def create_incident(_):
        barrier.wait(timeout=5)

        return record(
            supervisor,
            authorization,
            agent_id="test_agent",
            incident_type="concurrent_failure",
            description="Concurrent failure detection",
            severity="HIGH",
        )

    with ThreadPoolExecutor(max_workers=workers) as executor:
        results = list(executor.map(create_incident, range(workers)))

    incidents = listing(
        supervisor,
        authorization,
        "OPEN",
    )

    assert len(incidents) == 1
    assert len({
        result["incident_id"] for result in results
    }) == 1
    assert incidents[0]["occurrence_count"] == workers