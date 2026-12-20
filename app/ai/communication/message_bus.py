from dataclasses import dataclass, field
from datetime import datetime, timezone
from threading import RLock
from typing import Any
from uuid import uuid4

from app.ai.core.agent_registry import AgentRegistry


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
            "content": self.content,
            "correlation_id": self.correlation_id,
            "status": self.status,
            "created_at": self.created_at,
            "read_at": self.read_at
        }


class MessageBus:
    def __init__(self, registry: AgentRegistry):
        self.registry = registry
        self._messages: dict[str, AgentMessage] = {}
        self._lock = RLock()

    def send(
        self,
        sender_id: str,
        receiver_id: str,
        message_type: str,
        content: dict[str, Any],
        correlation_id: str | None = None
    ) -> AgentMessage:

        # Verify both agents are registered.
        self.registry.get(sender_id)
        self.registry.get(receiver_id)

        if sender_id == receiver_id:
            raise ValueError("An agent cannot message itself")

        if not message_type or not message_type.strip():
            raise ValueError("Message type cannot be empty")

        if not isinstance(content, dict):
            raise ValueError("Message content must be a dictionary")

        message = AgentMessage(
            message_id=str(uuid4()),
            sender_id=sender_id,
            receiver_id=receiver_id,
            message_type=message_type,
            content=content,
            correlation_id=correlation_id
        )

        with self._lock:
            self._messages[message.message_id] = message

        return message

    def receive(
        self,
        agent_id: str,
        unread_only: bool = True
    ) -> list[dict[str, Any]]:

        # Only registered agents can access their inbox.
        self.registry.get(agent_id)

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

    def get_message(self, message_id: str) -> dict[str, Any]:
        with self._lock:
            message = self._messages.get(message_id)

            if message is None:
                raise KeyError(f"Message not found: {message_id}")

            return message.to_dict()

    def history(self, agent_id: str) -> list[dict[str, Any]]:
        self.registry.get(agent_id)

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
        with self._lock:
            return len(self._messages)
