
import pytest

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.auth.models import initialize_auth_tables
from app.auth.routes import router as auth_router
from app.auth.service import create_user

from app.ai.runtime import create_ai_runtime
from app.ai.office import office_routes
from app.ai.monitoring.incident_manager import (
    initialize_incident_table,
    record_incident,
)


PASSWORD = "TestOfficePassword@123"

OFFICE_ENDPOINTS = [
    "/office/overview",
    "/office/agents",
    "/office/departments",
    "/office/tasks",
    "/office/health",
]


class FakeMonitoringEngine:
    def get_status(self):
        return {
            "running": False,
            "interval_seconds": 30,
            "total_checks": 0,
            "total_errors": 0,
        }


@pytest.fixture
def office_client(tmp_path, monkeypatch):
    db_path = tmp_path / "test_office_security.db"

    monkeypatch.setattr(
        "app.database.DB_PATH",
        db_path,
    )

    initialize_auth_tables()
    initialize_incident_table()

    for role in ("admin", "manager", "staff", "viewer"):
        create_user(
            username=role,
            display_name=f"Test {role.title()}",
            password=PASSWORD,
            role=role,
        )

    app = FastAPI()

    runtime = create_ai_runtime()
    runtime["monitoring_engine"] = FakeMonitoringEngine()
    app.state.ai_runtime = runtime

    app.include_router(auth_router)
    app.include_router(office_routes.router)

    return TestClient(app)


def login_as(client, role):
    response = client.post(
        "/auth/login",
        json={
            "username": role,
            "password": PASSWORD,
        },
    )

    assert response.status_code == 200

    return response.json()["csrf_token"]


@pytest.mark.parametrize("endpoint", OFFICE_ENDPOINTS)
def test_office_endpoints_require_login(office_client, endpoint):
    response = office_client.get(endpoint)

    assert response.status_code == 401


@pytest.mark.parametrize("role", ["admin", "manager"])
@pytest.mark.parametrize("endpoint", OFFICE_ENDPOINTS)
def test_authorized_roles_can_access_office(
    office_client,
    role,
    endpoint,
):
    login_as(office_client, role)

    response = office_client.get(endpoint)

    assert response.status_code == 200


@pytest.mark.parametrize("role", ["staff", "viewer"])
@pytest.mark.parametrize("endpoint", OFFICE_ENDPOINTS)
def test_unauthorized_roles_cannot_access_office(
    office_client,
    role,
    endpoint,
):
    login_as(office_client, role)

    response = office_client.get(endpoint)

    assert response.status_code == 403


def test_office_health_does_not_expose_incident_description(
    office_client,
):
    login_as(office_client, "manager")

    runtime = office_client.app.state.ai_runtime

    record_incident(
        actor=runtime["supervisor"],
        authorization=runtime["authorization"],
        agent_id="inventory_agent",
        incident_type="office_security_test",
        description="Confidential incident information",
        severity="HIGH",
    )

    response = office_client.get("/office/health")

    assert response.status_code == 200

    incident = response.json()["incidents"][0]

    assert incident["incident_type"] == "office_security_test"
    assert "description" not in incident
    assert "Confidential incident information" not in response.text
