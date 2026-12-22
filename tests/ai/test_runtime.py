from app.ai.runtime import create_ai_runtime


def test_runtime_registers_main_and_supervisor_agents():
    runtime = create_ai_runtime()

    registry = runtime["registry"]
    main_agent = runtime["main_agent"]
    supervisor = runtime["supervisor"]

    assert registry.get("main_agent") is main_agent
    assert registry.get("supervisor_agent") is supervisor
    assert registry.count() == 2


def test_runtime_shares_infrastructure():
    runtime = create_ai_runtime()

    main_agent = runtime["main_agent"]
    supervisor = runtime["supervisor"]

    assert main_agent.registry is runtime["registry"]
    assert main_agent.task_manager is runtime["task_manager"]
    assert main_agent.message_bus is runtime["message_bus"]

    assert supervisor.registry is runtime["registry"]
    assert supervisor.task_manager is runtime["task_manager"]
    assert supervisor.message_bus is runtime["message_bus"]


def test_runtime_connects_monitoring_engine():
    runtime = create_ai_runtime()

    monitoring_engine = runtime["monitoring_engine"]

    assert monitoring_engine.supervisor is runtime["supervisor"]
    assert monitoring_engine.interval_seconds == 30
    assert monitoring_engine.get_status()["running"] is False
