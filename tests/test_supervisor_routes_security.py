
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.auth.models import initialize_auth_tables
from app.auth.routes import router as auth_router
from app.auth.service import create_user

from app.ai.runtime import create_ai_runtime
from app.ai.monitoring import supervisor_routes
from app.ai.monitoring.incident_manager import (
    initialize_incident_table,
    record_incident,
)


PASSWORD = "TestSupervisorPassword@123"


class FakeMonitoringEngine:

    def __init__(self):
        self.running = False

    def get_status(self):
        return {"running": self.running}

    def start(self):
        if self.running:
            return False

        self.running = True
        return True

    def stop(self):
        if not self.running:
            return False

        self.running = False
        return True


@pytest.fixture
def supervisor_client(tmp_path, monkeypatch):

    db_path = tmp_path / "test_supervisor_security.db"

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
    app.include_router(supervisor_routes.router)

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


def test_supervisor_status_requires_login(supervisor_client):

    response = supervisor_client.get("/supervisor/status")

    assert response.status_code == 401


@pytest.mark.parametrize("role", ["admin", "manager"])
def test_supervisor_status_authorized(supervisor_client, role):

    login_as(supervisor_client, role)

    response = supervisor_client.get("/supervisor/status")

    assert response.status_code == 200


@pytest.mark.parametrize("role", ["staff", "viewer"])
def test_supervisor_status_denied(supervisor_client, role):

    login_as(supervisor_client, role)

    response = supervisor_client.get("/supervisor/status")

    assert response.status_code == 403


@pytest.mark.parametrize("role", ["staff", "viewer"])
@pytest.mark.parametrize("endpoint", ["/start", "/stop"])
def test_supervisor_control_denied(
    supervisor_client,
    role,
    endpoint,
):

    csrf = login_as(supervisor_client, role)

    response = supervisor_client.post(
        f"/supervisor{endpoint}",
        headers={"X-CSRF-Token": csrf},
    )

    assert response.status_code == 403


@pytest.mark.parametrize("role", ["admin", "manager"])
def test_supervisor_start_authorized(supervisor_client, role):

    csrf = login_as(supervisor_client, role)

    response = supervisor_client.post(
        "/supervisor/start",
        headers={"X-CSRF-Token": csrf},
    )

    assert response.status_code == 200
    assert response.json()["started"] is True


def test_supervisor_start_requires_csrf(supervisor_client):

    login_as(supervisor_client, "manager")

    response = supervisor_client.post("/supervisor/start")

    assert response.status_code == 403


@pytest.mark.parametrize("role", ["admin", "manager"])
def test_supervisor_stop_authorized(supervisor_client, role):

    csrf = login_as(supervisor_client, role)

    supervisor_client.post(
        "/supervisor/start",
        headers={"X-CSRF-Token": csrf},
    )

    response = supervisor_client.post(
        "/supervisor/stop",
        headers={"X-CSRF-Token": csrf},
    )

    assert response.status_code == 200
    assert response.json()["stopped"] is True


def test_incidents_require_login(supervisor_client):

    response = supervisor_client.get("/supervisor/incidents")

    assert response.status_code == 401


@pytest.mark.parametrize("role", ["staff", "viewer"])
def test_incidents_read_denied(supervisor_client, role):

    login_as(supervisor_client, role)

    response = supervisor_client.get("/supervisor/incidents")

    assert response.status_code == 403


def test_manager_can_read_incidents(supervisor_client):

    login_as(supervisor_client, "manager")

    runtime = supervisor_client.app.state.ai_runtime

    record_incident(
        actor=runtime["supervisor"],
        authorization=runtime["authorization"],
        agent_id="inventory_agent",
        incident_type="test_issue",
        description="Integration test incident",
        severity="HIGH",
    )

    response = supervisor_client.get("/supervisor/incidents")

    assert response.status_code == 200
    assert response.json()["total_incidents"] == 1
    assert response.json()["incidents"][0]["incident_type"] == "test_issue"


@pytest.mark.parametrize(
    "endpoint",
    [
        "/incidents/test-incident/acknowledge",
        "/incidents/test-incident/resolve",
    ],
)
def test_incident_changes_require_csrf(supervisor_client, endpoint):

    login_as(supervisor_client, "manager")

    response = supervisor_client.patch(
        f"/supervisor{endpoint}",
    )

    assert response.status_code == 403


@pytest.mark.parametrize(
    "endpoint",
    [
        "/incidents/test-incident/acknowledge",
        "/incidents/test-incident/resolve",
    ],
)
def test_staff_cannot_manage_incidents(
    supervisor_client,
    endpoint,
):

    csrf = login_as(supervisor_client, "staff")

    response = supervisor_client.patch(
        f"/supervisor{endpoint}",
        headers={"X-CSRF-Token": csrf},
    )

    assert response.status_code == 403


@pytest.mark.parametrize(
    "role",
    ["admin", "manager"],
)
@pytest.mark.parametrize(
    "operation",
    ["acknowledge", "resolve"],
)
def test_authorized_roles_can_manage_incidents(
    supervisor_client,
    monkeypatch,
    role,
    operation,
):

    csrf = login_as(supervisor_client, role)

    mocked_result = {
        "incident_id": "test-incident",
        "status": (
            "acknowledged"
            if operation == "acknowledge"
            else "resolved"
        ),
    }

    monkeypatch.setattr(
        supervisor_routes,
        f"{operation}_incident",
        lambda incident_id, **kwargs: mocked_result,
    )

    response = supervisor_client.patch(
        f"/supervisor/incidents/test-incident/{operation}",
        headers={"X-CSRF-Token": csrf},
    )

    assert response.status_code == 200
    assert response.json()["incident"] == mocked_result


@pytest.mark.parametrize(
    "role",
    ["staff", "viewer"],
)
@pytest.mark.parametrize(
    "operation",
    ["acknowledge", "resolve"],
)
def test_unauthorized_roles_cannot_manage_incidents(
    supervisor_client,
    role,
    operation,
):

    csrf = login_as(supervisor_client, role)

    response = supervisor_client.patch(
        f"/supervisor/incidents/test-incident/{operation}",
        headers={"X-CSRF-Token": csrf},
    )

    assert response.status_code == 403


@pytest.mark.parametrize(
    "operation",
    ["acknowledge", "resolve"],
)
def test_incident_management_requires_login(
    supervisor_client,
    operation,
):

    response = supervisor_client.patch(
        f"/supervisor/incidents/test-incident/{operation}",
    )

    assert response.status_code == 401


def test_admin_can_read_incidents(supervisor_client, monkeypatch):

    login_as(supervisor_client, "admin")

    monkeypatch.setattr(
        supervisor_routes,
        "list_incidents",
        lambda **kwargs: [],
    )

    response = supervisor_client.get("/supervisor/incidents")

    assert response.status_code == 200
    assert response.json()["total_incidents"] == 0
def test_acknowledge_incident_database_integration(supervisor_client):

    csrf = login_as(supervisor_client, "manager")
    runtime = supervisor_client.app.state.ai_runtime

    created = record_incident(
        actor=runtime["supervisor"],
        authorization=runtime["authorization"],
        agent_id="inventory_agent",
        incident_type="acknowledge_integration_test",
        description="Test incident acknowledgement",
        severity="HIGH",
    )

    incident_id = created["incident_id"]

    response = supervisor_client.patch(
        f"/supervisor/incidents/{incident_id}/acknowledge",
        headers={"X-CSRF-Token": csrf},
    )

    assert response.status_code == 200
    assert response.json()["incident"]["status"] == "ACKNOWLEDGED"


def test_resolve_incident_database_integration(supervisor_client):

    csrf = login_as(supervisor_client, "manager")
    runtime = supervisor_client.app.state.ai_runtime

    created = record_incident(
        actor=runtime["supervisor"],
        authorization=runtime["authorization"],
        agent_id="inventory_agent",
        incident_type="resolve_integration_test",
        description="Test incident resolution",
        severity="CRITICAL",
    )

    incident_id = created["incident_id"]

    response = supervisor_client.patch(
        f"/supervisor/incidents/{incident_id}/resolve",
        headers={"X-CSRF-Token": csrf},
    )

    assert response.status_code == 200

    incident = response.json()["incident"]

    assert incident["status"] == "RESOLVED"
    assert incident["resolved_at"] is not None