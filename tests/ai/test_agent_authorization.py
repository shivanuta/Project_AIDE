
import pytest

from app.ai.core.agent_registry import AgentRegistry
from app.ai.core.base_agent import BaseAgent
from app.ai.core.agent_authorization import AgentAuthorization


class MockAgent(BaseAgent):
    def __init__(self, agent_id):
        super().__init__(
            agent_id=agent_id,
            name=agent_id,
            department="Testing",
            description="Authorization test agent",
            capabilities=[],
        )

    def process(self, task):
        return {"success": True}


@pytest.fixture
def authorization_system():
    registry = AgentRegistry()

    agents = {
        agent_id: MockAgent(agent_id)
        for agent_id in (
            "main_agent",
            "supervisor_agent",
            "inventory_agent",
            "purchase_agent",
            "sales_agent",
            "customer_agent",
        )
    }

    for agent in agents.values():
        registry.register(agent)

    authorization = AgentAuthorization(registry)

    return registry, agents, authorization


def test_main_agent_can_create_tasks(authorization_system):
    _, agents, auth = authorization_system

    assert auth.has_permission(
        agents["main_agent"], "task.create"
    )


def test_supervisor_cannot_create_tasks(authorization_system):
    _, agents, auth = authorization_system

    assert not auth.has_permission(
        agents["supervisor_agent"], "task.create"
    )


@pytest.mark.parametrize(
    "agent_id",
    [
        "inventory_agent",
        "purchase_agent",
        "sales_agent",
        "customer_agent",
    ],
)
def test_department_agents_can_execute_assigned_tasks(
    authorization_system, agent_id
):
    _, agents, auth = authorization_system

    auth.require_task_execution(
        agents[agent_id],
        agent_id,
        "main_agent",
    )


def test_department_agent_cannot_execute_another_agent_task(
    authorization_system,
):
    _, agents, auth = authorization_system

    with pytest.raises(PermissionError):
        auth.require_task_execution(
            agents["inventory_agent"],
            "sales_agent",
            "main_agent",
        )


def test_main_agent_cannot_execute_unowned_task(
    authorization_system,
):
    _, agents, auth = authorization_system

    with pytest.raises(PermissionError):
        auth.require_task_execution(
            agents["main_agent"],
            "inventory_agent",
            "another_agent",
        )


def test_main_agent_can_assign_department_task(
    authorization_system,
):
    _, agents, auth = authorization_system

    auth.require_message_send(
        agents["main_agent"],
        "inventory_agent",
        "task_assignment",
    )


def test_supervisor_can_send_alert_to_main(
    authorization_system,
):
    _, agents, auth = authorization_system

    auth.require_message_send(
        agents["supervisor_agent"],
        "main_agent",
        "supervisor_alert",
    )


def test_supervisor_cannot_send_task_assignment(
    authorization_system,
):
    _, agents, auth = authorization_system

    with pytest.raises(PermissionError):
        auth.require_message_send(
            agents["supervisor_agent"],
            "inventory_agent",
            "task_assignment",
        )


def test_unregistered_agent_is_rejected(
    authorization_system,
):
    registry, _, auth = authorization_system
    rogue_agent = MockAgent("rogue_agent")

    with pytest.raises(PermissionError):
        auth.require_permission(
            rogue_agent,
            "task.create",
        )


def test_replaced_agent_object_is_rejected(
    authorization_system,
):
    registry, agents, auth = authorization_system

    fake_agent = MockAgent("main_agent")

    with pytest.raises(PermissionError):
        auth.require_permission(
            fake_agent,
            "task.create",
        )
def test_department_agent_cannot_execute_task_not_created_by_main(
    authorization_system,
):
    _, agents, auth = authorization_system

    with pytest.raises(PermissionError):
        auth.require_task_execution(
            agents["inventory_agent"],
            "inventory_agent",
            "rogue_agent",
        )