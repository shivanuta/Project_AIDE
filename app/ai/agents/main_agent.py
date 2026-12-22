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

        # Retrieve the department agent.
        # Convert missing-agent KeyError into ValueError.
        try:
            department_agent = self.registry.get(agent_id)
        except KeyError as error:
            raise ValueError(
                f"Agent not found: {agent_id}"
            ) from error

        # Prevent Main Agent from delegating to itself.
        if agent_id == self.agent_id:
            raise ValueError(
                "Main Agent cannot delegate to itself."
            )

        # Create department task.
        task = self.task_manager.create_task(
            agent_id=agent_id,
            description=description,
            payload=payload,
        )

        task_id = self._to_dict(task)["task_id"]

        # Send task assignment message.
        self.message_bus.send(
            sender_id=self.agent_id,
            receiver_id=agent_id,
            message_type="task_assignment",
            content={
                "task_id": task_id,
                "description": description,
                "payload": payload,
            },
            correlation_id=task_id,
        )

        # Execute department task.
        execution = self.task_manager.execute_task(task_id)
        execution_data = self._to_dict(execution)

        # Send execution result back to Main Agent.
        self.message_bus.send(
            sender_id=agent_id,
            receiver_id=self.agent_id,
            message_type="task_result",
            content={
                "task_id": task_id,
                "status": execution_data.get("status"),
                "result": execution_data.get("result"),
                "error": execution_data.get("error"),
            },
            correlation_id=task_id,
        )

        # Return department execution report.
        return {
            "task_id": task_id,
            "agent_id": agent_id,
            "agent_name": department_agent.name,
            "status": execution_data.get("status"),
            "result": execution_data.get("result"),
            "error": execution_data.get("error"),
        }

    def process(self, task: dict) -> dict:

        # Validate incoming request.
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

        # Delegate task to the requested department agent.
        report = self.delegate_task(
            agent_id,
            description,
            payload,
        )

        # Return final response.
        return {
            "request": description,
            "coordinator": self.name,
            "department_report": report,
        }
