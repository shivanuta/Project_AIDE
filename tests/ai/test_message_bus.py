
import threading

import pytest

from app.ai.core.agent_registry import AgentRegistry
from app.ai.core.base_agent import BaseAgent
from app.ai.core.agent_authorization import AgentAuthorization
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

    main = MockAgent("main_agent")
    supervisor = MockAgent("supervisor_agent")
    inventory = MockAgent("inventory_agent")
    purchase = MockAgent("purchase_agent")

    for agent in (main, supervisor, inventory, purchase):
        registry.register(agent)

    authorization = AgentAuthorization(registry)
    bus = MessageBus(registry, authorization)

    return {
        "registry": registry,
        "authorization": authorization,
        "bus": bus,
        "main": main,
        "supervisor": supervisor,
        "inventory": inventory,
        "purchase": purchase,
    }


def send_assignment(bus, main, receiver="inventory_agent", content=None):
    return bus.send(
        actor=main,
        receiver_id=receiver,
        message_type="task_assignment",
        content={} if content is None else content,
    )


def send_alert(bus, supervisor, content=None):
    return bus.send(
        actor=supervisor,
        receiver_id="main_agent",
        message_type="supervisor_alert",
        content={} if content is None else content,
    )


def test_send_message(message_system):
    system = message_system

    message = send_assignment(
        system["bus"],
        system["main"],
        content={"value": 100},
    )

    assert message.sender_id == "main_agent"
    assert message.receiver_id == "inventory_agent"
    assert message.message_type == "task_assignment"
    assert message.content == {"value": 100}
    assert message.status == "unread"


def test_send_message_with_correlation_id(message_system):
    system = message_system

    message = system["bus"].send(
        actor=system["main"],
        receiver_id="inventory_agent",
        message_type="task_assignment",
        content={},
        correlation_id="task-123",
    )

    assert message.correlation_id == "task-123"


def test_supervisor_can_send_alert(message_system):
    system = message_system

    message = send_alert(
        system["bus"],
        system["supervisor"],
        {"issue_count": 2},
    )

    assert message.sender_id == "supervisor_agent"
    assert message.receiver_id == "main_agent"
    assert message.message_type == "supervisor_alert"


def test_department_agent_cannot_send_assignment(message_system):
    system = message_system

    with pytest.raises(PermissionError):
        system["bus"].send(
            actor=system["inventory"],
            receiver_id="purchase_agent",
            message_type="task_assignment",
            content={},
        )


def test_supervisor_cannot_send_task_assignment(message_system):
    system = message_system

    with pytest.raises(PermissionError):
        system["bus"].send(
            actor=system["supervisor"],
            receiver_id="inventory_agent",
            message_type="task_assignment",
            content={},
        )


def test_main_agent_cannot_send_supervisor_alert(message_system):
    system = message_system

    with pytest.raises(PermissionError):
        system["bus"].send(
            actor=system["main"],
            receiver_id="inventory_agent",
            message_type="supervisor_alert",
            content={},
        )


def test_sender_identity_cannot_be_spoofed(message_system):
    system = message_system

    fake_main = MockAgent("main_agent")

    with pytest.raises(PermissionError):
        send_assignment(
            system["bus"],
            fake_main,
        )

    assert system["bus"].count() == 0


@pytest.mark.parametrize(
    "receiver_id,message_type,content",
    [
        ("", "task_assignment", {}),
        ("   ", "task_assignment", {}),
        ("inventory_agent", "", {}),
        ("inventory_agent", "   ", {}),
        ("inventory_agent", "task_assignment", "invalid"),
    ],
)
def test_send_rejects_invalid_message(
    message_system,
    receiver_id,
    message_type,
    content,
):
    system = message_system

    with pytest.raises(ValueError):
        system["bus"].send(
            actor=system["main"],
            receiver_id=receiver_id,
            message_type=message_type,
            content=content,
        )


def test_send_rejects_missing_receiver(message_system):
    system = message_system

    with pytest.raises(PermissionError):
        system["bus"].send(
            actor=system["main"],
            receiver_id="missing_agent",
            message_type="task_assignment",
            content={},
        )


def test_send_rejects_self_message(message_system):
    system = message_system

    with pytest.raises(PermissionError):
        system["bus"].send(
            actor=system["main"],
            receiver_id="main_agent",
            message_type="task_assignment",
            content={},
        )


@pytest.mark.parametrize(
    "correlation_id",
    [123, True, [], {}],
)
def test_send_rejects_invalid_correlation_id(
    message_system,
    correlation_id,
):
    system = message_system

    with pytest.raises(ValueError):
        system["bus"].send(
            actor=system["main"],
            receiver_id="inventory_agent",
            message_type="task_assignment",
            content={},
            correlation_id=correlation_id,
        )


def test_receive_message(message_system):
    system = message_system

    send_assignment(
        system["bus"],
        system["main"],
        content={"message": "Hello"},
    )

    messages = system["bus"].receive(system["inventory"])

    assert len(messages) == 1
    assert messages[0]["sender_id"] == "main_agent"
    assert messages[0]["status"] == "read"
    assert messages[0]["read_at"] is not None


def test_receive_only_own_messages(message_system):
    system = message_system

    send_assignment(system["bus"], system["main"])

    send_alert(
        system["bus"],
        system["supervisor"],
        {"id": 2},
    )

    inventory_messages = system["bus"].receive(
        system["inventory"]
    )

    assert len(inventory_messages) == 1
    assert inventory_messages[0]["receiver_id"] == "inventory_agent"


def test_receive_unread_only(message_system):
    system = message_system

    send_assignment(system["bus"], system["main"])

    assert len(
        system["bus"].receive(system["inventory"])
    ) == 1

    assert system["bus"].receive(system["inventory"]) == []


def test_receive_all_messages(message_system):
    system = message_system

    send_assignment(
        system["bus"],
        system["main"],
        content={"id": 1},
    )

    send_assignment(
        system["bus"],
        system["main"],
        content={"id": 2},
    )

    system["bus"].receive(system["inventory"])

    messages = system["bus"].receive(
        system["inventory"],
        unread_only=False,
    )

    assert len(messages) == 2
    assert all(
        message["status"] == "read"
        for message in messages
    )


def test_department_agent_cannot_receive_another_inbox(message_system):
    system = message_system

    send_assignment(system["bus"], system["main"])

    with pytest.raises(PermissionError):
        system["bus"].receive("inventory_agent")


@pytest.mark.parametrize(
    "unread_only",
    [None, 123, "true", []],
)
def test_receive_rejects_invalid_unread_only_type(
    message_system,
    unread_only,
):
    system = message_system

    with pytest.raises(ValueError):
        system["bus"].receive(
            system["inventory"],
            unread_only=unread_only,
        )


def test_get_message_as_sender(message_system):
    system = message_system

    message = send_assignment(
        system["bus"],
        system["main"],
        content={"value": 10},
    )

    result = system["bus"].get_message(
        message.message_id,
        actor=system["main"],
    )

    assert result["message_id"] == message.message_id
    assert result["content"]["value"] == 10


def test_get_message_as_receiver(message_system):
    system = message_system

    message = send_assignment(
        system["bus"],
        system["main"],
    )

    result = system["bus"].get_message(
        message.message_id,
        actor=system["inventory"],
    )

    assert result["message_id"] == message.message_id


def test_get_message_rejects_unrelated_agent(message_system):
    system = message_system

    message = send_assignment(
        system["bus"],
        system["main"],
    )

    with pytest.raises(PermissionError):
        system["bus"].get_message(
            message.message_id,
            actor=system["purchase"],
        )


def test_get_missing_message(message_system):
    system = message_system

    with pytest.raises(KeyError):
        system["bus"].get_message(
            "missing_message",
            actor=system["main"],
        )


def test_message_history(message_system):
    system = message_system

    send_assignment(system["bus"], system["main"])

    send_alert(system["bus"], system["supervisor"])

    history = system["bus"].history(system["main"])

    assert len(history) == 2
    assert all(
        message["sender_id"] == "main_agent"
        or message["receiver_id"] == "main_agent"
        for message in history
    )


def test_history_contains_only_own_messages(message_system):
    system = message_system

    send_assignment(system["bus"], system["main"])

    send_alert(system["bus"], system["supervisor"])

    inventory_history = system["bus"].history(
        system["inventory"]
    )

    assert len(inventory_history) == 1
    assert inventory_history[0]["receiver_id"] == "inventory_agent"


def test_unregistered_agent_cannot_read_history(message_system):
    system = message_system

    fake_agent = MockAgent("inventory_agent")

    with pytest.raises(PermissionError):
        system["bus"].history(fake_agent)


def test_message_count(message_system):
    system = message_system

    send_assignment(system["bus"], system["main"])
    send_alert(system["bus"], system["supervisor"])

    assert system["bus"].count() == 2


def test_concurrent_message_creation(message_system):
    system = message_system
    bus = system["bus"]
    main = system["main"]

    messages = []
    lock = threading.Lock()

    def send_message(index):
        message = send_assignment(
            bus,
            main,
            content={"index": index},
        )

        with lock:
            messages.append(message)

    threads = [
        threading.Thread(
            target=send_message,
            args=(index,),
        )
        for index in range(50)
    ]

    for thread in threads:
        thread.start()

    for thread in threads:
        thread.join(timeout=3)

    assert all(not thread.is_alive() for thread in threads)
    assert len(messages) == 50
    assert bus.count() == 50
    assert len({
        message.message_id for message in messages
    }) == 50


def test_send_message_content_is_isolated(message_system):
    system = message_system

    content = {"details": {"value": 100}}

    message = send_assignment(
        system["bus"],
        system["main"],
        content=content,
    )

    content["details"]["value"] = 999

    stored = system["bus"].get_message(
        message.message_id,
        actor=system["main"],
    )

    assert stored["content"]["details"]["value"] == 100


def test_returned_message_content_is_isolated(message_system):
    system = message_system

    message = send_assignment(
        system["bus"],
        system["main"],
        content={"details": {"value": 100}},
    )

    message.content["details"]["value"] = 999

    stored = system["bus"].get_message(
        message.message_id,
        actor=system["main"],
    )

    assert stored["content"]["details"]["value"] == 100


def test_received_message_content_is_isolated(message_system):
    system = message_system

    send_assignment(
        system["bus"],
        system["main"],
        content={"details": {"value": 100}},
    )

    received = system["bus"].receive(system["inventory"])

    received[0]["content"]["details"]["value"] = 999

    history = system["bus"].history(system["inventory"])

    assert history[0]["content"]["details"]["value"] == 100


def test_authorization_registry_must_match():
    registry_one = AgentRegistry()
    registry_two = AgentRegistry()

    authorization = AgentAuthorization(registry_one)

    with pytest.raises(ValueError):
        MessageBus(registry_two, authorization)
def test_get_message_rejects_unregistered_agent(
    message_system,
):
    system = message_system

    message = send_assignment(
        system["bus"],
        system["main"],
    )

    fake_agent = MockAgent("main_agent")

    with pytest.raises(PermissionError):
        system["bus"].get_message(
            message.message_id,
            actor=fake_agent,
        )


def test_message_history_does_not_expose_other_agents_messages(
    message_system,
):
    system = message_system

    send_assignment(
        system["bus"],
        system["main"],
    )

    send_alert(
        system["bus"],
        system["supervisor"],
    )

    inventory_history = system["bus"].history(
        system["inventory"],
    )

    assert all(
        message["sender_id"] == "inventory_agent"
        or message["receiver_id"] == "inventory_agent"
        for message in inventory_history
    )