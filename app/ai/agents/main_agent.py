
from app.ai.core.base_agent import BaseAgent


class MainAgent(BaseAgent):
    """Central coordinator for Project_AIDE."""

    def __init__(self, registry, task_manager, message_bus):
        super().__init__(
            agent_id="main_agent",
            name="Main Agent",
            department="Management",
            description="Coordinates Vajraa department agents.",
            capabilities=[
                "receive_business_requests",
                "delegate_tasks",
                "collect_results",
                "report_results",
            ],
        )

        self.registry = registry
        self.task_manager = task_manager
        self.message_bus = message_bus

    @staticmethod
    def _to_dict(value):
        if isinstance(value, dict):
            return value

        if hasattr(value, "to_dict"):
            return value.to_dict()

        raise TypeError("Unexpected response format.")

    def delegate_task(self, agent_id, description, payload):

        try:
            department_agent = self.registry.get(agent_id)
        except KeyError as error:
            raise ValueError(
                f"Agent not found: {agent_id}"
            ) from error

        if agent_id == self.agent_id:
            raise ValueError(
                "Main Agent cannot delegate to itself."
            )

        # Create task with verified Main Agent identity.
        task = self.task_manager.create_task(
            agent_id=agent_id,
            description=description,
            payload=payload,
            actor=self,
        )

        task_id = self._to_dict(task)["task_id"]

        # Send authorized task assignment.
        self.message_bus.send(
            actor=self,
            receiver_id=agent_id,
            message_type="task_assignment",
            content={
                "task_id": task_id,
                "description": description,
                "payload": payload,
            },
            correlation_id=task_id,
        )

        # Execute delegated task with verified identity.
        execution = self.task_manager.execute_task(
            task_id,
            actor=self,
        )

        execution_data = self._to_dict(execution)

        # TaskManager returns the actual execution result.
        # Main Agent does not impersonate the department agent.
        return {
            "task_id": task_id,
            "agent_id": agent_id,
            "agent_name": department_agent.name,
            "executed_by": agent_id,
            "status": execution_data.get("status"),
            "result": execution_data.get("result"),
            "error": execution_data.get("error"),
        }

    def process(self, task: dict) -> dict:

        if not isinstance(task, dict):
            raise ValueError(
                "Main Agent expects a dictionary."
            )

        agent_id = task.get("agent_id")
        description = task.get("description")
        payload = task.get("payload", {})

        if not agent_id:
            raise ValueError(
                "Please specify the department agent ID."
            )

        if not description:
            raise ValueError(
                "Please provide a task description."
            )

        if not isinstance(payload, dict):
            raise ValueError(
                "Task payload must be a dictionary."
            )

        report = self.delegate_task(
            agent_id,
            description,
            payload,
        )

        return {
            "request": description,
            "coordinator": self.name,
            "department_report": report,
        }