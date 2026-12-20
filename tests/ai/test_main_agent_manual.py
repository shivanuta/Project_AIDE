from app.ai.core.base_agent import BaseAgent
from app.ai.core.agent_registry import AgentRegistry
from app.ai.core.task_manager import TaskManager
from app.ai.communication.message_bus import MessageBus
from app.ai.agents.main_agent import MainAgent


class TestInventoryAgent(BaseAgent):
    def __init__(self):
        super().__init__(
            agent_id="inventory_agent",
            name="Inventory Agent",
            department="Inventory",
            description="Handles inventory requests.",
            capabilities=["check_stock"],
        )

    def process(self, task: dict) -> dict:
        product = task.get("product", "Unknown product")
        return {
            "product": product,
            "available_stock": 120,
            "status": "Stock check completed",
        }


# 1. Create the shared components.
registry = AgentRegistry()
task_manager = TaskManager(registry)
message_bus = MessageBus(registry)

# 2. Register the Inventory Agent.
inventory_agent = TestInventoryAgent()
registry.register(inventory_agent)

# 3. Create and register the Main Agent.
main_agent = MainAgent(registry, task_manager, message_bus)
registry.register(main_agent)

# 4. Submit a request to Main Agent.
result = main_agent.run({
    "agent_id": "inventory_agent",
    "description": "Check stock availability for metal boxes.",
    "payload": {
        "product": "Metal Box 4M"
    },
})

print("\n========== MAIN AGENT RESULT ==========")
print(result.to_dict())

print("\n========== INVENTORY AGENT MESSAGES ==========")
for message in message_bus.receive("inventory_agent"):
    print(message)

print("\n========== MAIN AGENT MESSAGES ==========")
for message in message_bus.receive("main_agent"):
    print(message)

print("\n========== REGISTERED AGENTS ==========")
print(registry.list_agents())
