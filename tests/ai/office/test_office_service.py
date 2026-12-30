
import pytest

from app.ai.core.agent_registry import AgentRegistry
from app.ai.core.base_agent import BaseAgent
from app.ai.core.agent_authorization import AgentAuthorization
from app.ai.core.task_manager import TaskManager
from app.ai.office.office_service import OfficeService



class MockAgent(BaseAgent):
    def __init__(
        self,
        agent_id,
        name,
        department,
    ):
        super().__init__(
            agent_id=agent_id,
            name=name,
            department=department,
            description="Office service test agent",
            capabilities=["testing"],
        )

    def process(self, task):
        return {"success": True}


class MockSupervisor(MockAgent):
    def __init__(self):
        super().__init__(
            "supervisor_agent",
            "Supervisor",
            "Management",
        )


class MockMonitoring:
    def get_status(self):
        return {
            "running": False,
            "interval_seconds": 30,
            "total_checks": 0,
            "total_errors": 0,
        }


@pytest.fixture
def office_system(incident_db):
    registry = AgentRegistry()

    main_agent = MockAgent(
        "main_agent", "Main Agent", "Management"
    )
    supervisor = MockSupervisor()
    inventory = MockAgent(
        "inventory_agent", "Inventory Agent", "Inventory"
    )
    purchase = MockAgent(
        "purchase_agent", "Purchase Agent", "Purchase"
    )

    for agent in (main_agent, supervisor, inventory, purchase):
        registry.register(agent)

    authorization = AgentAuthorization(registry)
    task_manager = TaskManager(registry, authorization)

    runtime = {
        "registry": registry,
        "task_manager": task_manager,
        "supervisor": supervisor,
        "authorization": authorization,
        "monitoring_engine": MockMonitoring(),
    }

    service = OfficeService(runtime)

    return {
        "registry": registry,
        "main_agent": main_agent,
        "supervisor": supervisor,
        "inventory": inventory,
        "purchase": purchase,
        "authorization": authorization,
        "task_manager": task_manager,
        "service": service,
    }


def test_office_service_rejects_invalid_runtime():
    with pytest.raises(TypeError):
        OfficeService(None)


def test_office_service_rejects_missing_runtime_components():
    with pytest.raises(ValueError):
        OfficeService({"registry": AgentRegistry()})


def test_get_agents_returns_registered_agents(office_system):
    result = office_system["service"].get_agents()

    assert result["total_agents"] == 4
    assert len(result["agents"]) == 4


def test_get_agents_excludes_unapproved_fields(office_system):
    result = office_system["service"].get_agents()

    forbidden_fields = {
        "password",
        "token",
        "last_error",
        "internal_state",
    }

    for agent in result["agents"]:
        assert forbidden_fields.isdisjoint(agent)


def test_get_departments_groups_agents(office_system):
    result = office_system["service"].get_departments()

    assert result["total_departments"] == 3

    departments = {
        item["department"]: item
        for item in result["departments"]
    }

    assert departments["Management"]["total_agents"] == 2
    assert departments["Inventory"]["total_agents"] == 1
    assert departments["Purchase"]["total_agents"] == 1


def test_get_tasks_returns_safe_task_summary(office_system):
    system = office_system

    task = system["task_manager"].create_task(
        "inventory_agent",
        "Sensitive task description",
        {"secret": "private-payload"},
        actor=system["main_agent"],
    )

    result = system["service"].get_tasks()

    assert result["total_tasks"] == 1
    assert result["status_counts"]["pending"] == 1
    assert result["tasks"][0]["task_id"] == task.task_id

    forbidden_fields = {
        "description",
        "payload",
        "result",
        "error",
        "created_by",
    }

    assert forbidden_fields.isdisjoint(result["tasks"][0])


def test_get_health_returns_safe_incident_data(office_system):
    system = office_system

    from app.ai.monitoring.incident_manager import record_incident

    record_incident(
        actor=system["supervisor"],
        authorization=system["authorization"],
        agent_id="inventory_agent",
        incident_type="test_failure",
        description="Sensitive incident description",
        severity="HIGH",
    )

    result = system["service"].get_health()

    assert result["total_incidents"] == 1
    assert result["incident_severity_counts"]["HIGH"] == 1

    incident = result["incidents"][0]

    assert incident["severity"] == "HIGH"
    assert "description" not in incident


def test_get_overview_returns_summary(office_system):
    result = office_system["service"].get_overview()

    assert result["agent_summary"]["total"] == 4
    assert result["task_summary"]["total"] == 0
    assert result["incident_summary"]["total"] == 0


def test_office_service_does_not_modify_registry(office_system):
    system = office_system
    before = system["registry"].count()

    system["service"].get_agents()
    system["service"].get_departments()

    assert system["registry"].count() == before
def test_department_agent_can_only_read_own_tasks(office_system):
    system = office_system

    inventory_task = system["task_manager"].create_task(
        "inventory_agent",
        "Inventory task",
        {},
        actor=system["main_agent"],
    )

    system["task_manager"].create_task(
        "purchase_agent",
        "Purchase task",
        {},
        actor=system["main_agent"],
    )

    tasks = system["task_manager"].list_tasks(
        actor=system["inventory"]
    )

    assert len(tasks) == 1
    assert tasks[0]["task_id"] == inventory_task.task_id
    assert all(
        task["agent_id"] == "inventory_agent"
        for task in tasks
    )

def test_office_service_rejects_unregistered_supervisor_for_tasks(
    office_system,
):
    system = office_system

    system["registry"].unregister("supervisor_agent")

    with pytest.raises(PermissionError):
        system["service"].get_tasks()


def test_office_service_rejects_unregistered_supervisor_for_incidents(
    office_system,
):
    system = office_system

    system["registry"].unregister("supervisor_agent")

    with pytest.raises(PermissionError):
        system["service"].get_health()
