from app.ai.core.agent_registry import AgentRegistry
from app.ai.core.task_manager import TaskManager
from app.ai.communication.message_bus import MessageBus

from app.ai.agents.main_agent import MainAgent
from app.ai.agents.supervisor_agent import SupervisorAgent

from app.ai.monitoring.monitoring_engine import MonitoringEngine


def create_ai_runtime():
    """
    Create shared AI infrastructure for Project_AIDE.
    """

    # Shared infrastructure
    registry = AgentRegistry()
    task_manager = TaskManager(registry)
    message_bus = MessageBus(registry)

    # Main Agent
    main_agent = MainAgent(
        registry=registry,
        task_manager=task_manager,
        message_bus=message_bus,
    )
    registry.register(main_agent)

    # Independent Supervisor
    supervisor = SupervisorAgent(
        registry=registry,
        task_manager=task_manager,
        message_bus=message_bus,
    )
    registry.register(supervisor)

    # Background monitoring
    monitoring_engine = MonitoringEngine(
        supervisor=supervisor,
        interval_seconds=30,
    )

    return {
        "registry": registry,
        "task_manager": task_manager,
        "message_bus": message_bus,
        "main_agent": main_agent,
        "supervisor": supervisor,
        "monitoring_engine": monitoring_engine,
    }
