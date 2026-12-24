
import threading

import pytest

from app.ai.core.agent_registry import AgentRegistry
from app.ai.core.base_agent import BaseAgent
from app.ai.communication.message_bus import MessageBus


class MockAgent(BaseAgent):
    def __init__(self, agent_id):
        super().__init__(
            agent_id=agent_id,
            name=agent_id.replace("_", " ").title(),
            department="Testing",
            description="Message bus test agent",
            capabilities=["messaging"],
        )

    def process(self, task):
        return {"success": True}


@pytest.fixture
def message_system():
    registry = AgentRegistry()

    registry.register(MockAgent("agent_a"))
    registry.register(MockAgent("agent_b"))
    registry.register(MockAgent("agent_c"))

    bus = MessageBus(registry)

    return registry, bus


def test_send_message(message_system):
    registry, bus = message_system

    message = bus.send(
        "agent_a",
        "agent_b",
        "test_message",
        {"value": 100},
    )

    assert message.sender_id == "agent_a"
    assert message.receiver_id == "agent_b"
    assert message.message_type == "test_message"
    assert message.content == {"value": 100}
    assert message.status == "unread"


def test_send_message_with_correlation_id(message_system):
    registry, bus = message_system

    message = bus.send(
        "agent_a",
        "agent_b",
        "task_assignment",
        {},
        correlation_id="task-123",
    )

    assert message.correlation_id == "task-123"


@pytest.mark.parametrize(
    "sender,receiver,message_type,content",
    [
        ("missing", "agent_b", "test", {}),
        ("agent_a", "missing", "test", {}),
        ("agent_a", "agent_a", "test", {}),
        ("agent_a", "agent_b", "", {}),
        ("agent_a", "agent_b", "   ", {}),
        ("agent_a", "agent_b", "test", "invalid"),
    ],
)
def test_send_rejects_invalid_message(
    message_system, sender, receiver, message_type, content
):
    registry, bus = message_system

    with pytest.raises((ValueError, KeyError)):
        bus.send(sender, receiver, message_type, content)


def test_receive_message(message_system):
    registry, bus = message_system

    bus.send(
        "agent_a",
        "agent_b",
        "notification",
        {"message": "Hello"},
    )

    messages = bus.receive("agent_b")

    assert len(messages) == 1
    assert messages[0]["sender_id"] == "agent_a"
    assert messages[0]["status"] == "read"
    assert messages[0]["read_at"] is not None


def test_receive_only_own_messages(message_system):
    registry, bus = message_system

    bus.send("agent_a", "agent_b", "test", {"id": 1})
    bus.send("agent_c", "agent_a", "test", {"id": 2})

    messages = bus.receive("agent_b")

    assert len(messages) == 1
    assert messages[0]["content"]["id"] == 1


def test_receive_unread_only(message_system):
    registry, bus = message_system

    bus.send("agent_a", "agent_b", "test", {"id": 1})

    assert len(bus.receive("agent_b")) == 1
    assert bus.receive("agent_b") == []


def test_receive_all_messages(message_system):
    registry, bus = message_system

    bus.send("agent_a", "agent_b", "test", {"id": 1})
    bus.send("agent_a", "agent_b", "test", {"id": 2})

    bus.receive("agent_b")

    messages = bus.receive("agent_b", unread_only=False)

    assert len(messages) == 2
    assert all(message["status"] == "read" for message in messages)


def test_receive_rejects_unregistered_agent(message_system):
    registry, bus = message_system

    with pytest.raises(KeyError):
        bus.receive("missing_agent")


def test_get_message(message_system):
    registry, bus = message_system

    message = bus.send(
        "agent_a",
        "agent_b",
        "test",
        {"value": 10},
    )

    result = bus.get_message(message.message_id)

    assert result["message_id"] == message.message_id
    assert result["content"]["value"] == 10


def test_get_missing_message(message_system):
    registry, bus = message_system

    with pytest.raises(KeyError):
        bus.get_message("missing_message")


def test_message_history(message_system):
    registry, bus = message_system

    bus.send("agent_a", "agent_b", "test", {"id": 1})
    bus.send("agent_b", "agent_c", "test", {"id": 2})
    bus.send("agent_c", "agent_a", "test", {"id": 3})

    history = bus.history("agent_a")

    assert len(history) == 2
    assert all(
        message["sender_id"] == "agent_a"
        or message["receiver_id"] == "agent_a"
        for message in history
    )


def test_history_rejects_unregistered_agent(message_system):
    registry, bus = message_system

    with pytest.raises(KeyError):
        bus.history("missing_agent")


def test_message_count(message_system):
    registry, bus = message_system

    bus.send("agent_a", "agent_b", "test", {})
    bus.send("agent_b", "agent_c", "test", {})

    assert bus.count() == 2


def test_concurrent_message_creation(message_system):
    registry, bus = message_system

    messages = []
    lock = threading.Lock()

    def send_message(index):
        message = bus.send(
            "agent_a",
            "agent_b",
            "concurrent_test",
            {"index": index},
        )

        with lock:
            messages.append(message)

    threads = [
        threading.Thread(target=send_message, args=(index,))
        for index in range(50)
    ]

    for thread in threads:
        thread.start()

    for thread in threads:
        thread.join(timeout=3)

    assert all(not thread.is_alive() for thread in threads)
    assert len(messages) == 50
    assert bus.count() == 50
    assert len({message.message_id for message in messages}) == 50