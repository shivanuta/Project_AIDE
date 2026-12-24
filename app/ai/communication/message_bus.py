
from copy import deepcopy
from dataclasses import dataclass, field
from datetime import datetime, timezone
from threading import RLock
from typing import Any
from uuid import uuid4

from app.ai.core.agent_registry import AgentRegistry
from app.ai.core.agent_authorization import AgentAuthorization
from app.ai.core.base_agent import BaseAgent


def current_time():
    return datetime.now(timezone.utc).isoformat()


@dataclass
class AgentMessage:
    message_id: str
    sender_id: str
    receiver_id: str
    message_type: str
    content: dict[str, Any]
    correlation_id: str | None = None
    status: str = "unread"
    created_at: str = field(default_factory=current_time)
    read_at: str | None = None

    def to_dict(self):
        return {
            "message_id": self.message_id,
            "sender_id": self.sender_id,
            "receiver_id": self.receiver_id,
            "message_type": self.message_type,
            "content": deepcopy(self.content),
            "correlation_id": self.correlation_id,
            "status": self.status,
            "created_at": self.created_at,
            "read_at": self.read_at,
        }


class MessageBus:
    def __init__(
        self,
        registry: AgentRegistry,
        authorization: AgentAuthorization,
    ):
        if not isinstance(registry, AgentRegistry):
            raise TypeError("MessageBus requires an AgentRegistry")

        if not isinstance(authorization, AgentAuthorization):
            raise TypeError(
                "MessageBus requires an AgentAuthorization"
            )

        if authorization.registry is not registry:
            raise ValueError(
                "MessageBus and authorization must use the same registry"
            )

        self.registry = registry
        self.authorization = authorization
        self._messages: dict[str, AgentMessage] = {}
        self._lock = RLock()

    def send(
        self,
        actor: BaseAgent,
        receiver_id: str,
        message_type: str,
        content: dict[str, Any],
        correlation_id: str | None = None,
    ) -> AgentMessage:

        if not isinstance(receiver_id, str) or not receiver_id.strip():
            raise ValueError("Receiver ID cannot be empty")

        if (
            not isinstance(message_type, str)
            or not message_type.strip()
        ):
            raise ValueError("Message type cannot be empty")

        if not isinstance(content, dict):
            raise ValueError("Message content must be a dictionary")

        if correlation_id is not None and (
            not isinstance(correlation_id, str)
            or not correlation_id.strip()
        ):
            raise ValueError(
                "Correlation ID must be a non-empty string or None"
            )

        receiver_id = receiver_id.strip()
        message_type = message_type.strip()

        # Verify actor identity and message-sending permission.
        self.authorization.require_message_send(
            actor,
            receiver_id,
            message_type,
        )

        sender_id = actor.agent_id

        # Verify receiver exists.
        self.registry.get(receiver_id)

        if sender_id == receiver_id:
            raise ValueError("An agent cannot message itself")

        stored_content = deepcopy(content)

        message = AgentMessage(
            message_id=str(uuid4()),
            sender_id=sender_id,
            receiver_id=receiver_id,
            message_type=message_type,
            content=stored_content,
            correlation_id=correlation_id,
        )

        with self._lock:
            self._messages[message.message_id] = message

        return deepcopy(message)

    def receive(
        self,
        actor: BaseAgent,
        unread_only: bool = True,
    ) -> list[dict[str, Any]]:

        if not isinstance(unread_only, bool):
            raise ValueError("unread_only must be a boolean")

        self.authorization.require_permission(
            actor,
            "message.read_own",
        )

        agent_id = actor.agent_id
        received_messages = []

        with self._lock:
            for message in self._messages.values():

                if message.receiver_id != agent_id:
                    continue

                if unread_only and message.status != "unread":
                    continue

                if message.status == "unread":
                    message.status = "read"
                    message.read_at = current_time()

                received_messages.append(message.to_dict())

        return received_messages

    def get_message(
        self,
        message_id: str,
        *,
        actor: BaseAgent,
    ) -> dict[str, Any]:

        self.authorization.require_permission(
            actor,
            "message.read_own",
        )

        with self._lock:
            message = self._messages.get(message_id)

            if message is None:
                raise KeyError(f"Message not found: {message_id}")

            if actor.agent_id not in {
                message.sender_id,
                message.receiver_id,
            }:
                raise PermissionError(
                    "Agent cannot access another agent's message"
                )

            return message.to_dict()

    def history(
        self,
        actor: BaseAgent,
    ) -> list[dict[str, Any]]:

        self.authorization.require_permission(
            actor,
            "message.read_own",
        )

        agent_id = actor.agent_id

        with self._lock:
            return [
                message.to_dict()
                for message in self._messages.values()
                if (
                    message.sender_id == agent_id
                    or message.receiver_id == agent_id
                )
            ]

    def count(self):
        # Aggregate internal metric; does not expose message content.
        with self._lock:
            return len(self._messages)