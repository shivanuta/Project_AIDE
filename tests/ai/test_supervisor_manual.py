from app.ai.core.base_agent import BaseAgent
from app.ai.core.agent_registry import AgentRegistry
from app.ai.core.task_manager import TaskManager
from app.ai.communication.message_bus import MessageBus
from app.ai.agents.main_agent import MainAgent
from app.ai.agents.supervisor_agent import SupervisorAgent


class FailingTestAgent(BaseAgent):
    def __init__(self):
        super().__init__(
            agent_id="test_failure_agent",
            name="Test Failure Agent",
            department="Testing",
            description="Agent used to test Supervisor failure detection.",
            capabilities=["simulate_failure"],
        )

    def process(self, task: dict) -> dict:
        raise RuntimeError("Simulated failure for Supervisor testing.")


# 1. Create shared infrastructure.
registry = AgentRegistry()
task_manager = TaskManager(registry)
message_bus = MessageBus(registry)

# 2. Register Main Agent.
main_agent = MainAgent(registry, task_manager, message_bus)
registry.register(main_agent)

# 3. Register a healthy Inventory Agent.
class TestInventoryAgent(BaseAgent):
    def __init__(self):
        super().__init__(
            agent_id="inventory_agent",
            name="Inventory Agent",
            department="Inventory",
            description="Test inventory department.",
            capabilities=["check_stock"],
        )

    def process(self, task: dict) -> dict:
        return {"status": "healthy"}


registry.register(TestInventoryAgent())

# 4. Register a test agent that will fail.
failing_agent = FailingTestAgent()
registry.register(failing_agent)

# 5. Register Supervisor Agent.
supervisor = SupervisorAgent(registry, task_manager, message_bus)
registry.register(supervisor)

# 6. Create and execute a task that deliberately fails.
task = task_manager.create_task(
    agent_id="test_failure_agent",
    description="Simulate an agent failure.",
    payload={},
)

task_id = task.to_dict()["task_id"]
failed_result = task_manager.execute_task(task_id)

print("\n========== SIMULATED FAILURE ==========")
print(failed_result)

# 7. Ask Supervisor to inspect the system.
supervisor_result = supervisor.run({})

print("\n========== SUPERVISOR HEALTH REPORT ==========")
print(supervisor_result.to_dict())

# 8. Check whether Main Agent received an alert.
print("\n========== MAIN AGENT ALERTS ==========")
for message in message_bus.receive("main_agent"):
    print(message)

print("\n========== REGISTERED AGENTS ==========")
print(registry.list_agents())
