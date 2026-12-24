
from copy import deepcopy
from dataclasses import dataclass, field
from datetime import datetime, timezone
from math import isfinite
from threading import RLock
from typing import Any
from uuid import uuid4

from app.ai.core.agent_registry import AgentRegistry


def current_time():
    return datetime.now(timezone.utc).isoformat()


@dataclass
class TaskRecord:
    task_id: str
    agent_id: str
    description: str
    payload: dict[str, Any]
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

    def __init__(self, registry: AgentRegistry):
        if not isinstance(registry, AgentRegistry):
            raise TypeError("TaskManager requires an AgentRegistry")

        self.registry = registry
        self._tasks: dict[str, TaskRecord] = {}
        self._lock = RLock()

    def create_task(
        self,
        agent_id: str,
        description: str,
        payload: dict[str, Any],
        timeout_seconds: float = 300.0,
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

        # Validate agent existence and isolate the stored payload.
        self.registry.get(agent_id)
        stored_payload = deepcopy(payload)

        task = TaskRecord(
            task_id=str(uuid4()),
            agent_id=agent_id,
            description=description.strip(),
            payload=stored_payload,
            timeout_seconds=float(timeout_seconds),
        )

        with self._lock:
            self._tasks[task.task_id] = task

        return task

    def execute_task(self, task_id: str) -> dict[str, Any]:

        with self._lock:
            task = self._tasks.get(task_id)

            if task is None:
                raise KeyError(f"Task not found: {task_id}")

            if task.status != "pending":
                raise ValueError(
                    f"Task cannot execute because its status is "
                    f"'{task.status}'"
                )

            # Resolve the agent before transitioning to running.
            agent = self.registry.get(task.agent_id)

            # Isolate execution input from the stored task payload.
            execution_payload = deepcopy(task.payload)

            task.status = "running"
            task.started_at = current_time()

        try:
            agent_result = agent.run(execution_payload)

            with self._lock:
                task.result = agent_result.to_dict()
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

    def get_task(self, task_id: str) -> dict[str, Any]:

        with self._lock:
            task = self._tasks.get(task_id)

            if task is None:
                raise KeyError(f"Task not found: {task_id}")

            return task.to_dict()

    def list_tasks(self, status: str | None = None):

        if status is not None and not isinstance(status, str):
            raise ValueError("Task status must be a string or None")

        with self._lock:
            tasks = list(self._tasks.values())

            if status:
                tasks = [
                    task for task in tasks
                    if task.status == status
                ]

            return [task.to_dict() for task in tasks]

    def get_overdue_tasks(self):

        with self._lock:
            return [
                task_data
                for task in self._tasks.values()
                if (task_data := task.to_dict())["is_overdue"]
            ]

    def count(self):

        with self._lock:
            return len(self._tasks)