from app.ai.core.base_agent import BaseAgent


class AgentRegistry:
    def __init__(self):
        self._agents: dict[str, BaseAgent] = {}

    def register(self, agent: BaseAgent):
        if not isinstance(agent, BaseAgent):
            raise TypeError("Only BaseAgent instances can be registered")

        if agent.agent_id in self._agents:
            raise ValueError(
                f"Agent already registered: {agent.agent_id}"
            )

        self._agents[agent.agent_id] = agent
        return agent

    def get(self, agent_id: str) -> BaseAgent:
        agent = self._agents.get(agent_id)

        if agent is None:
            raise KeyError(f"Agent not found: {agent_id}")

        return agent

    def unregister(self, agent_id: str):
        if agent_id not in self._agents:
            raise KeyError(f"Agent not found: {agent_id}")

        return self._agents.pop(agent_id)

    def list_agents(self):
        return [
            agent.get_info()
            for agent in self._agents.values()
        ]

    def find_by_department(self, department: str):
        return [
            agent
            for agent in self._agents.values()
            if agent.department.lower() == department.lower()
        ]

    def find_by_capability(self, capability: str):
        return [
            agent
            for agent in self._agents.values()
            if capability.lower() in [
                item.lower() for item in agent.capabilities
            ]
        ]

    def count(self):
        return len(self._agents)
