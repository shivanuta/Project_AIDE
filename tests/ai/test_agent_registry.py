
import threading

import pytest

from app.ai.core.agent_registry import AgentRegistry
from app.ai.core.base_agent import BaseAgent


class MockAgent(BaseAgent):
    def __init__(
        self,
        agent_id="test_agent",
        name="Test Agent",
        department="Testing",
        capabilities=None,
    ):
        super().__init__(
            agent_id=agent_id,
            name=name,
            department=department,
            description="Agent used for registry testing.",
            capabilities=capabilities or ["testing"],
        )

    def process(self, task):
        return {"success": True}


def test_register_agent():
    registry = AgentRegistry()
    agent = MockAgent()

    result = registry.register(agent)

    assert result is agent
    assert registry.count() == 1


def test_register_rejects_invalid_agent():
    registry = AgentRegistry()

    with pytest.raises(TypeError):
        registry.register("not an agent")


def test_register_rejects_duplicate_agent_id():
    registry = AgentRegistry()

    registry.register(MockAgent())

    duplicate = MockAgent()

    with pytest.raises(ValueError, match="Agent already registered"):
        registry.register(duplicate)


def test_get_registered_agent():
    registry = AgentRegistry()
    agent = MockAgent()

    registry.register(agent)

    assert registry.get("test_agent") is agent


def test_get_missing_agent():
    registry = AgentRegistry()

    with pytest.raises(KeyError, match="Agent not found"):
        registry.get("missing_agent")


def test_unregister_agent():
    registry = AgentRegistry()
    agent = MockAgent()

    registry.register(agent)

    removed = registry.unregister("test_agent")

    assert removed is agent
    assert registry.count() == 0


def test_unregister_missing_agent():
    registry = AgentRegistry()

    with pytest.raises(KeyError, match="Agent not found"):
        registry.unregister("missing_agent")


def test_list_agents():
    registry = AgentRegistry()

    first = MockAgent(
        agent_id="inventory_agent",
        name="Inventory Agent",
        department="Inventory",
    )

    second = MockAgent(
        agent_id="purchase_agent",
        name="Purchase Agent",
        department="Purchase",
    )

    registry.register(first)
    registry.register(second)

    agents = registry.list_agents()

    assert len(agents) == 2
    assert agents[0]["agent_id"] == "inventory_agent"
    assert agents[1]["agent_id"] == "purchase_agent"


def test_find_by_department():
    registry = AgentRegistry()

    inventory = MockAgent(
        agent_id="inventory_agent",
        department="Inventory",
    )

    purchase = MockAgent(
        agent_id="purchase_agent",
        department="Purchase",
    )

    registry.register(inventory)
    registry.register(purchase)

    results = registry.find_by_department("inventory")

    assert results == [inventory]


def test_find_by_department_is_case_insensitive():
    registry = AgentRegistry()

    inventory = MockAgent(
        agent_id="inventory_agent",
        department="Inventory",
    )

    registry.register(inventory)

    assert registry.find_by_department("INVENTORY") == [inventory]


def test_find_by_capability():
    registry = AgentRegistry()

    inventory = MockAgent(
        agent_id="inventory_agent",
        capabilities=["check_stock", "get_inventory"],
    )

    purchase = MockAgent(
        agent_id="purchase_agent",
        capabilities=["get_purchases"],
    )

    registry.register(inventory)
    registry.register(purchase)

    results = registry.find_by_capability("check_stock")

    assert results == [inventory]


def test_find_by_capability_is_case_insensitive():
    registry = AgentRegistry()

    agent = MockAgent(
        capabilities=["Check_Stock"],
    )

    registry.register(agent)

    assert registry.find_by_capability("check_stock") == [agent]


def test_find_by_department_returns_empty_list():
    registry = AgentRegistry()

    assert registry.find_by_department("Unknown") == []


def test_find_by_capability_returns_empty_list():
    registry = AgentRegistry()

    assert registry.find_by_capability("unknown") == []


def test_count_returns_registered_agent_count():
    registry = AgentRegistry()

    registry.register(MockAgent("agent_1"))
    registry.register(MockAgent("agent_2"))
    registry.register(MockAgent("agent_3"))

    assert registry.count() == 3


def test_concurrent_registration():
    registry = AgentRegistry()

    agents = [
        MockAgent(agent_id=f"agent_{index}")
        for index in range(50)
    ]

    threads = [
        threading.Thread(target=registry.register, args=(agent,))
        for agent in agents
    ]

    for thread in threads:
        thread.start()

    for thread in threads:
        thread.join(timeout=3)

    assert all(not thread.is_alive() for thread in threads)
    assert registry.count() == 50

    for agent in agents:
        assert registry.get(agent.agent_id) is agent
def test_list_agents_returns_isolated_information():
    registry = AgentRegistry()
    registry.register(MockAgent())

    agents = registry.list_agents()
    agents[0]["capabilities"].append("delete")

    current = registry.list_agents()

    assert "delete" not in current[0]["capabilities"]


@pytest.mark.parametrize("value", [None, 123, True, []])
def test_find_by_department_rejects_invalid_type(value):
    registry = AgentRegistry()

    with pytest.raises(ValueError, match="Department must be a string"):
        registry.find_by_department(value)
@pytest.mark.parametrize(
    "value",
    [None, 123, True, []],
)
def test_find_by_capability_rejects_invalid_type(value):
    registry = AgentRegistry()

    with pytest.raises(
        ValueError,
        match="Capability must be a string",
    ):
        registry.find_by_capability(value)