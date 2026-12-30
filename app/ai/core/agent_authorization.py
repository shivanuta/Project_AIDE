
from app.ai.core.agent_registry import AgentRegistry
from app.ai.core.base_agent import BaseAgent


class AgentAuthorization:
    """Central application-level authorization policy."""

    MAIN_AGENT = "main_agent"
    SUPERVISOR_AGENT = "supervisor_agent"

    DEPARTMENT_AGENTS = frozenset({
        "inventory_agent",
        "purchase_agent",
        "sales_agent",
        "customer_agent",
    })

    def __init__(self, registry: AgentRegistry):
        if not isinstance(registry, AgentRegistry):
            raise TypeError(
                "AgentAuthorization requires an AgentRegistry"
            )

        self.registry = registry

        self._permissions = {
            self.MAIN_AGENT: frozenset({
                "task.create",
                "task.execute_delegated",
                "task.read_all",
                "task.read_overdue",
                "message.send_assignment",
                "message.read_own",
            }),
            self.SUPERVISOR_AGENT: frozenset({
                "task.read_all",
                "task.read_overdue",
                "task.read",
                "message.send_alert",
                "message.read_own",
                "incident.record",
                "incident.list",
                "incident.resolve",
            }),
            "inventory_agent": frozenset({
                "task.execute_assigned",
                "task.read_own",
                "message.read_own",
            }),
            "purchase_agent": frozenset({
                "task.execute_assigned",
                "task.read_own",
                "message.read_own",
            }),
            "sales_agent": frozenset({
                "task.execute_assigned",
                "task.read_own",
                "message.read_own",
            }),
            "customer_agent": frozenset({
                "task.execute_assigned",
                "task.read_own",
                "message.read_own",
            }),
        }

    def _validate_actor(self, actor: BaseAgent) -> str:
        if not isinstance(actor, BaseAgent):
            raise PermissionError("Invalid agent identity")

        try:
            registered_agent = self.registry.get(actor.agent_id)
        except KeyError as error:
            raise PermissionError(
                "Agent is not registered"
            ) from error

        if registered_agent is not actor:
            raise PermissionError(
                "Agent identity verification failed"
            )

        return actor.agent_id

    def has_permission(
        self,
        actor: BaseAgent,
        permission: str,
    ) -> bool:
        if not isinstance(permission, str) or not permission.strip():
            return False

        try:
            agent_id = self._validate_actor(actor)
        except PermissionError:
            return False

        return permission in self._permissions.get(
            agent_id, frozenset()
        )

    def require_permission(
        self,
        actor: BaseAgent,
        permission: str,
    ) -> None:
        agent_id = self._validate_actor(actor)

        if permission not in self._permissions.get(
            agent_id, frozenset()
        ):
            raise PermissionError(
                f"Agent '{agent_id}' is not authorized "
                f"to perform '{permission}'"
            )

    def require_task_execution(
        self,
        actor: BaseAgent,
        task_agent_id: str,
        created_by: str,
    ) -> None:
        actor_id = self._validate_actor(actor)

        if actor_id == self.MAIN_AGENT:
            self.require_permission(
                actor, "task.execute_delegated"
            )

            if created_by != self.MAIN_AGENT:
                raise PermissionError(
                    "Main Agent can execute only tasks "
                    "created by Main Agent"
                )

            if task_agent_id not in self.DEPARTMENT_AGENTS:
                raise PermissionError(
                    "Main Agent cannot execute tasks "
                    "for this target agent"
                )

            return

        self.require_permission(
            actor, "task.execute_assigned"
        )
        if created_by != self.MAIN_AGENT:
            raise PermissionError(
                "Department Agents can execute only tasks "
                "created by Main Agent"
            )
        if task_agent_id != actor_id:
            raise PermissionError(
                "Agent can execute only its own assigned tasks"
            )

    def require_message_send(
        self,
        actor: BaseAgent,
        receiver_id: str,
        message_type: str,
    ) -> None:
        actor_id = self._validate_actor(actor)

        if actor_id == self.MAIN_AGENT:
            self.require_permission(
                actor, "message.send_assignment"
            )
            if (
                receiver_id in self.DEPARTMENT_AGENTS
                and message_type == "task_assignment"
            ):
                return

        if (
            actor_id == self.SUPERVISOR_AGENT
            and receiver_id == self.MAIN_AGENT
            and message_type == "supervisor_alert"
        ):
            self.require_permission(actor, "message.send_alert")
            return

        raise PermissionError(
            f"Agent '{actor_id}' cannot send "
            f"'{message_type}' to '{receiver_id}'"
        )

    def require_task_read(
        self,
        actor: BaseAgent,
        task_agent_id: str,
    ) -> None:
        actor_id = self._validate_actor(actor)

        if actor_id in {
            self.MAIN_AGENT,
            self.SUPERVISOR_AGENT,
        }:
            self.require_permission(actor, "task.read_all")
            return

        if actor_id in self.DEPARTMENT_AGENTS:
            self.require_permission(actor, "task.read_own")

            if task_agent_id != actor_id:
                raise PermissionError(
                    "Agent can read only its own assigned tasks"
                )
            return

        raise PermissionError(
            "Agent is not authorized to read tasks"
        )