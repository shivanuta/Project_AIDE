
from copy import deepcopy
from dataclasses import dataclass, field
from datetime import datetime, timezone
from math import isfinite
from threading import RLock
from typing import Any
from uuid import uuid4

from app.ai.core.agent_registry import AgentRegistry
from app.ai.core.agent_authorization import AgentAuthorization
from app.ai.core.base_agent import BaseAgent


def current_time():
    return datetime.now(timezone.utc).isoformat()


@dataclass
class TaskRecord:
    task_id: str
    agent_id: str
    description: str
    payload: dict[str, Any]
    created_by: str
    status: str = "pending"
    result: dict[str, Any] | None = None
    error: str | None = None
    created_at: str = field(default_factory=current_time)
    started_at: str | None = None
    completed_at: str | None = None
    timeout_seconds: float = 300.0

    def to_dict(self):
        duration_seconds = None
        is_overdue = False

        if self.started_at:
            start = datetime.fromisoformat(self.started_at)
            end = (
                datetime.fromisoformat(self.completed_at)
                if self.completed_at
                else datetime.now(timezone.utc)
            )

            duration_seconds = round(
                (end - start).total_seconds(), 2
            )

            is_overdue = (
                self.status == "running"
                and duration_seconds >= self.timeout_seconds
            )

        return {
            "task_id": self.task_id,
            "agent_id": self.agent_id,
            "description": self.description,
            "payload": deepcopy(self.payload),
            "created_by": self.created_by,
            "status": self.status,
            "result": deepcopy(self.result),
            "error": self.error,
            "created_at": self.created_at,
            "started_at": self.started_at,
            "completed_at": self.completed_at,
            "timeout_seconds": self.timeout_seconds,
            "duration_seconds": duration_seconds,
            "is_overdue": is_overdue,
        }


class TaskManager:

    def __init__(
        self,
        registry: AgentRegistry,
        authorization: AgentAuthorization,
    ):
        if not isinstance(registry, AgentRegistry):
            raise TypeError(
                "TaskManager requires an AgentRegistry"
            )

        if not isinstance(authorization, AgentAuthorization):
            raise TypeError(
                "TaskManager requires an AgentAuthorization"
            )

        if authorization.registry is not registry:
            raise ValueError(
                "TaskManager and AgentAuthorization "
                "must use the same registry"
            )

        self.registry = registry
        self.authorization = authorization
        self._tasks: dict[str, TaskRecord] = {}
        self._lock = RLock()

    def create_task(
        self,
        agent_id: str,
        description: str,
        payload: dict[str, Any],
        timeout_seconds: float = 300.0,
        *,
        actor: BaseAgent,
    ) -> TaskRecord:

        if not isinstance(agent_id, str) or not agent_id.strip():
            raise ValueError("Agent ID cannot be empty")

        if not isinstance(description, str) or not description.strip():
            raise ValueError("Task description cannot be empty")

        if not isinstance(payload, dict):
            raise ValueError("Task payload must be a dictionary")

        if (
            isinstance(timeout_seconds, bool)
            or not isinstance(timeout_seconds, (int, float))
            or not isfinite(timeout_seconds)
            or timeout_seconds <= 0
        ):
            raise ValueError(
                "Task timeout must be a positive finite number"
            )

        agent_id = agent_id.strip()

        # Verify identity and permission before creating a task.
        self.authorization.require_permission(actor, "task.create")
        self.registry.get(agent_id)

        stored_payload = deepcopy(payload)

        task = TaskRecord(
            task_id=str(uuid4()),
            agent_id=agent_id,
            description=description.strip(),
            payload=stored_payload,
            created_by=actor.agent_id,
            timeout_seconds=float(timeout_seconds),
        )

        with self._lock:
            self._tasks[task.task_id] = task

        return deepcopy(task)

    def execute_task(
        self,
        task_id: str,
        *,
        actor: BaseAgent,
    ) -> dict[str, Any]:

        with self._lock:
            task = self._tasks.get(task_id)

            if task is None:
                raise KeyError(f"Task not found: {task_id}")

            # Authorization happens before changing task state.
            self.authorization.require_task_execution(
                actor,
                task.agent_id,
                task.created_by,
            )

            if task.status != "pending":
                raise ValueError(
                    f"Task cannot execute because its status is "
                    f"'{task.status}'"
                )

            agent = self.registry.get(task.agent_id)
            execution_payload = deepcopy(task.payload)

            task.status = "running"
            task.started_at = current_time()

        try:
            agent_result = agent.run(execution_payload)

            with self._lock:
                task.result = deepcopy(agent_result.to_dict())
                task.status = agent_result.status
                task.error = agent_result.error
                task.completed_at = current_time()

                return task.to_dict()

        except Exception as error:
            with self._lock:
                task.status = "failed"
                task.error = str(error)
                task.completed_at = current_time()

                return task.to_dict()

    def get_task(
        self,
        task_id: str,
        *,
        actor: BaseAgent,
    ) -> dict[str, Any]:

        with self._lock:
            task = self._tasks.get(task_id)

            if task is None:
                raise KeyError(f"Task not found: {task_id}")

            self._authorize_read(actor, task)

            return task.to_dict()


    def list_tasks(
        self,
        status: str | None = None,
        *,
        actor: BaseAgent,
    ) -> list[dict[str, Any]]:

        # Main Agent and Supervisor can see all tasks.
        if self.authorization.has_permission(actor, "task.read_all"):
            agent_id = None
        else:
            # Department agents can see only their own tasks.
            self.authorization.require_permission(
                actor, "task.read_own"
            )
            agent_id = actor.agent_id

        with self._lock:
            tasks = list(self._tasks.values())

            if agent_id is not None:
                tasks = [
                    task for task in tasks
                    if task.agent_id == agent_id
                ]

            if status is not None:
                tasks = [
                    task for task in tasks
                    if task.status == status
                ]

            return [task.to_dict() for task in tasks]


    def get_overdue_tasks(
        self,
        *,
        actor: BaseAgent,
    ) -> list[dict[str, Any]]:

        self.authorization.require_permission(
            actor, "task.read_overdue"
        )

        with self._lock:
            return [
                task_data
                for task in self._tasks.values()
                if (task_data := task.to_dict())["is_overdue"]
            ]

    def _authorize_read(
        self,
        actor: BaseAgent,
        task: TaskRecord,
    ) -> None:
        self.authorization.require_task_read(actor=actor, task_agent_id=task.agent_id,)

    def count(self):
        # Aggregate-only internal metric; no task data is exposed.
        with self._lock:
            return len(self._tasks)
