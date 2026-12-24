
from threading import RLock

from app.ai.core.base_agent import BaseAgent


class AgentRegistry:
    def __init__(self):
        self._agents: dict[str, BaseAgent] = {}
        self._lock = RLock()

    def register(self, agent: BaseAgent):
        if not isinstance(agent, BaseAgent):
            raise TypeError("Only BaseAgent instances can be registered")

        with self._lock:
            if agent.agent_id in self._agents:
                raise ValueError(
                    f"Agent already registered: {agent.agent_id}"
                )

            self._agents[agent.agent_id] = agent

        return agent

    def get(self, agent_id: str) -> BaseAgent:
        with self._lock:
            agent = self._agents.get(agent_id)

            if agent is None:
                raise KeyError(f"Agent not found: {agent_id}")

            return agent

    def unregister(self, agent_id: str):
        with self._lock:
            if agent_id not in self._agents:
                raise KeyError(f"Agent not found: {agent_id}")

            return self._agents.pop(agent_id)

    def list_agents(self):
        with self._lock:
            agents = list(self._agents.values())

        return [agent.get_info() for agent in agents]

    def find_by_department(self, department: str):
        if not isinstance(department, str):
            raise ValueError("Department must be a string")

        normalized = department.strip().casefold()

        with self._lock:
            return [
                agent
                for agent in self._agents.values()
                if agent.department.casefold() == normalized
            ]

    def find_by_capability(self, capability: str):
        if not isinstance(capability, str):
            raise ValueError("Capability must be a string")

        normalized = capability.strip().casefold()

        with self._lock:
            return [
                agent
                for agent in self._agents.values()
                if any(
                    item.casefold() == normalized
                    for item in agent.capabilities
                )
            ]

    def count(self):
        with self._lock:
            return len(self._agents)