
from abc import ABC, abstractmethod
from copy import deepcopy
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any
import threading
import time


def utc_now():
    return datetime.now(timezone.utc).isoformat()


@dataclass
class AgentResult:
    agent_id: str
    status: str
    message: str
    data: dict[str, Any] = field(default_factory=dict)
    error: str | None = None
    duration_ms: float = 0.0
    completed_at: str = field(default_factory=utc_now)

    def to_dict(self):
        return {
            "agent_id": self.agent_id,
            "status": self.status,
            "message": self.message,
            "data": deepcopy(self.data),
            "error": self.error,
            "duration_ms": self.duration_ms,
            "completed_at": self.completed_at,
        }


class BaseAgent(ABC):

    def __init__(
        self,
        agent_id: str,
        name: str,
        department: str,
        description: str,
        capabilities: list[str] | None = None,
    ):
        if not isinstance(agent_id, str) or not agent_id.strip():
            raise ValueError("Agent ID cannot be empty")

        if not isinstance(name, str) or not name.strip():
            raise ValueError("Agent name cannot be empty")

        if not isinstance(department, str):
            raise ValueError("Agent department must be a string")

        if not isinstance(description, str):
            raise ValueError("Agent description must be a string")

        if capabilities is None:
            capabilities = []

        if not isinstance(capabilities, list):
            raise ValueError("Agent capabilities must be a list")

        if any(
            not isinstance(item, str) or not item.strip()
            for item in capabilities
        ):
            raise ValueError(
                "Agent capabilities must contain non-empty strings"
            )

        # Immutable agent identity and configuration.
        self._agent_id = agent_id.strip()
        self.name = name.strip()
        self._department = department.strip()
        self.description = description.strip()
        self._capabilities = tuple(capabilities)

        # Dynamic runtime state.
        self.status = "idle"
        self.last_error = None
        self.last_active = None

        self.started_at = None
        self.last_started_at = None
        self.last_completed_at = None

        self._active_started_monotonic = None
        self._state_lock = threading.Lock()

    @property
    def agent_id(self) -> str:
        return self._agent_id

    @property
    def department(self) -> str:
        return self._department

    @property
    def capabilities(self) -> tuple[str, ...]:
        return self._capabilities

    @abstractmethod
    def process(self, task: dict[str, Any]) -> dict[str, Any]:
        """Every department agent implements its own business logic."""
        raise NotImplementedError

    def run(self, task: dict[str, Any]) -> AgentResult:
        start_time = time.perf_counter()

        with self._state_lock:
            if self.status == "working":
                return AgentResult(
                    agent_id=self.agent_id,
                    status="failed",
                    message="Agent is already processing another task",
                    error="Agent is busy",
                )

            self.status = "working"
            self.last_error = None
            self.started_at = utc_now()
            self.last_started_at = self.started_at
            self._active_started_monotonic = time.monotonic()

        try:
            if not isinstance(task, dict):
                raise ValueError("Task must be a dictionary")

            result = self.process(deepcopy(task))

            if not isinstance(result, dict):
                raise TypeError(
                    "Agent process() must return a dictionary"
                )

            result = deepcopy(result)
            completed_at = utc_now()

            with self._state_lock:
                self.status = "idle"
                self.last_active = completed_at
                self.last_completed_at = completed_at
                self.started_at = None
                self._active_started_monotonic = None

            return AgentResult(
                agent_id=self.agent_id,
                status="completed",
                message="Task completed successfully",
                data=result,
                duration_ms=round(
                    (time.perf_counter() - start_time) * 1000, 2
                ),
                completed_at=completed_at,
            )

        except Exception as error:
            completed_at = utc_now()

            with self._state_lock:
                self.status = "error"
                self.last_error = str(error)
                self.last_completed_at = completed_at
                self.started_at = None
                self._active_started_monotonic = None

            return AgentResult(
                agent_id=self.agent_id,
                status="failed",
                message="Agent could not complete the task",
                error=str(error),
                duration_ms=round(
                    (time.perf_counter() - start_time) * 1000, 2
                ),
                completed_at=completed_at,
            )

    def get_info(self):
        with self._state_lock:
            active_duration = None

            if self._active_started_monotonic is not None:
                active_duration = round(
                    time.monotonic()
                    - self._active_started_monotonic,
                    2,
                )

            return {
                "agent_id": self.agent_id,
                "name": self.name,
                "department": self.department,
                "description": self.description,
                "capabilities": list(self.capabilities),
                "status": self.status,
                "last_error": self.last_error,
                "last_active": self.last_active,
                "started_at": self.started_at,
                "last_started_at": self.last_started_at,
                "last_completed_at": self.last_completed_at,
                "active_duration_seconds": active_duration,
            }