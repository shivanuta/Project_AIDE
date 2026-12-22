
import pytest

from app.ai.monitoring.incident_manager import (
    record_incident,
    list_incidents,
    acknowledge_incident,
    resolve_incident,
)


def test_create_incident(incident_db):
    result = record_incident(
        agent_id="test_agent",
        incident_type="agent_error",
        description="Simulated agent failure",
        severity="HIGH",
    )

    incidents = list_incidents(status="OPEN")

    assert result["action"] == "created"
    assert len(incidents) == 1
    assert incidents[0]["severity"] == "HIGH"
    assert incidents[0]["occurrence_count"] == 1


def test_duplicate_incident_updates_occurrence_count(incident_db):
    first = record_incident(
        agent_id="test_agent",
        incident_type="agent_error",
        description="Simulated failure",
        severity="HIGH",
    )

    second = record_incident(
        agent_id="test_agent",
        incident_type="agent_error",
        description="Simulated failure again",
        severity="HIGH",
    )

    incidents = list_incidents(status="OPEN")

    assert first["incident_id"] == second["incident_id"]
    assert second["action"] == "updated"
    assert len(incidents) == 1
    assert incidents[0]["occurrence_count"] == 2


def test_incident_severity_escalation(incident_db):
    first = record_incident(
        agent_id="test_agent",
        incident_type="agent_error",
        description="Initial failure",
        severity="HIGH",
    )

    second = record_incident(
        agent_id="test_agent",
        incident_type="agent_error",
        description="Failure became critical",
        severity="CRITICAL",
    )

    incidents = list_incidents(status="OPEN")

    assert first["incident_id"] == second["incident_id"]
    assert second["action"] == "severity_escalated"
    assert incidents[0]["severity"] == "CRITICAL"


def test_incident_severity_cannot_be_downgraded(incident_db):
    record_incident(
        agent_id="test_agent",
        incident_type="agent_error",
        description="Critical failure",
        severity="CRITICAL",
    )

    result = record_incident(
        agent_id="test_agent",
        incident_type="agent_error",
        description="Failure detected again",
        severity="HIGH",
    )

    incidents = list_incidents(status="OPEN")

    assert result["action"] == "updated"
    assert incidents[0]["severity"] == "CRITICAL"


def test_acknowledge_incident(incident_db):
    created = record_incident(
        agent_id="test_agent",
        incident_type="agent_error",
        description="Test acknowledgement",
        severity="HIGH",
    )

    result = acknowledge_incident(created["incident_id"])

    assert result["status"] == "ACKNOWLEDGED"
    assert len(list_incidents(status="OPEN")) == 0
    assert len(list_incidents(status="ACKNOWLEDGED")) == 1


def test_resolve_incident(incident_db):
    created = record_incident(
        agent_id="test_agent",
        incident_type="agent_error",
        description="Test resolution",
        severity="HIGH",
    )

    result = resolve_incident(created["incident_id"])

    assert result["status"] == "RESOLVED"
    assert len(list_incidents(status="OPEN")) == 0
    assert len(list_incidents(status="RESOLVED")) == 1


def test_invalid_severity_is_rejected(incident_db):
    with pytest.raises(ValueError):
        record_incident(
            agent_id="test_agent",
            incident_type="agent_error",
            description="Invalid severity test",
            severity="URGENT",
        )


def test_empty_incident_details_are_rejected(incident_db):
    with pytest.raises(ValueError):
        record_incident(
            agent_id="",
            incident_type="agent_error",
            description="Invalid agent",
            severity="HIGH",
        )
