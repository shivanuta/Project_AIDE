
from app.ai.core.agent_registry import AgentRegistry
from app.ai.core.agent_authorization import AgentAuthorization
from app.ai.core.task_manager import TaskManager
from app.ai.communication.message_bus import MessageBus

from app.ai.agents.main_agent import MainAgent
from app.ai.agents.supervisor_agent import SupervisorAgent
from app.ai.agents.inventory_agent import InventoryAgent
from app.ai.agents.purchase_agent import PurchaseAgent
from app.ai.agents.sales_agent import SalesAgent
from app.ai.agents.customer_agent import CustomerAgent

from app.ai.monitoring.monitoring_engine import MonitoringEngine


def create_ai_runtime():
    """
    Create shared AI infrastructure for Project_AIDE
    and register all available agents.
    """

    registry = AgentRegistry()

    # One central authorization policy shared by infrastructure.
    authorization = AgentAuthorization(registry)

    task_manager = TaskManager(
        registry,
        authorization,
    )

    message_bus = MessageBus(
        registry,
        authorization,
    )

    main_agent = MainAgent(
        registry=registry,
        task_manager=task_manager,
        message_bus=message_bus,
    )
    registry.register(main_agent)

    supervisor = SupervisorAgent(
        registry=registry,
        task_manager=task_manager,
        message_bus=message_bus,
    )
    registry.register(supervisor)

    inventory_agent = InventoryAgent()
    registry.register(inventory_agent)

    purchase_agent = PurchaseAgent()
    registry.register(purchase_agent)

    sales_agent = SalesAgent()
    registry.register(sales_agent)

    customer_agent = CustomerAgent()
    registry.register(customer_agent)

    monitoring_engine = MonitoringEngine(
        supervisor=supervisor,
        interval_seconds=30,
    )

    return {
        "registry": registry,
        "authorization": authorization,
        "task_manager": task_manager,
        "message_bus": message_bus,
        "main_agent": main_agent,
        "supervisor": supervisor,
        "inventory_agent": inventory_agent,
        "purchase_agent": purchase_agent,
        "sales_agent": sales_agent,
        "customer_agent": customer_agent,
        "monitoring_engine": monitoring_engine,
    }
