
from collections import Counter, defaultdict

from app.ai.monitoring.incident_manager import list_incidents


class OfficeService:
    """
    Read-only aggregation service for the Project_AIDE Virtual Office.

    Uses the existing AI runtime as its single source of truth.
    Does not create, execute, modify or delete AI tasks.
    """

    REQUIRED_RUNTIME_KEYS = {
        "registry",
        "task_manager",
        "supervisor",
        "authorization",
        "monitoring_engine",
    }

    def __init__(self, runtime):
        if not isinstance(runtime, dict):
            raise TypeError("Runtime must be a dictionary")

        missing = self.REQUIRED_RUNTIME_KEYS - runtime.keys()

        if missing:
            raise ValueError(
                f"Runtime is missing required components: "
                f"{', '.join(sorted(missing))}"
            )

        self.registry = runtime["registry"]
        self.task_manager = runtime["task_manager"]
        self.supervisor = runtime["supervisor"]
        self.authorization = runtime["authorization"]
        self.monitoring_engine = runtime["monitoring_engine"]

    def _get_agents(self):
        """Return sanitized registered agent information."""

        agents = self.registry.list_agents()

        allowed_fields = {
            "agent_id",
            "name",
            "department",
            "description",
            "capabilities",
            "status",
            "last_active",
            "started_at",
            "last_started_at",
            "last_completed_at",
            "active_duration_seconds",
        }

        return [
            {
                key: agent[key]
                for key in allowed_fields
                if key in agent
            }
            for agent in agents
        ]

    def _get_tasks(self):
        """Retrieve tasks using existing supervisor authorization."""

        return self.task_manager.list_tasks(
            actor=self.supervisor
        )

    def _get_incidents(self, status=None):
        """Retrieve incidents through existing agent authorization."""

        return list_incidents(
            actor=self.supervisor,
            authorization=self.authorization,
            status=status,
        )

    @staticmethod
    def _sanitize_task(task):
        """Expose only operational task metadata."""

        allowed_fields = {
            "task_id",
            "agent_id",
            "status",
            "created_at",
            "started_at",
            "completed_at",
            "duration_seconds",
            "timeout_seconds",
            "is_overdue",
        }

        return {
            key: task[key]
            for key in allowed_fields
            if key in task
        }

    @staticmethod
    def _sanitize_incident(incident):
        """Exclude incident descriptions and internal details."""

        allowed_fields = {
            "incident_id",
            "agent_id",
            "incident_type",
            "severity",
            "status",
            "first_detected_at",
            "last_detected_at",
            "occurrence_count",
            "resolved_at",
        }

        return {
            key: incident[key]
            for key in allowed_fields
            if key in incident
        }

    @staticmethod
    def _count_status(items):
        return dict(
            Counter(item.get("status", "unknown") for item in items)
        )

    def get_agents(self):
        """Return sanitized virtual employee information."""
        agents = self._get_agents()
        return {
            "total_agents": len(agents),
            "agents": agents,
        }

    def get_departments(self):
        """Group registered agents by their actual departments."""

        departments = defaultdict(list)

        for agent in self._get_agents():
            departments[agent["department"]].append(agent)

        result = []

        for department, agents in sorted(departments.items()):
            result.append({
                "department": department,
                "total_agents": len(agents),
                "status_counts": self._count_status(agents),
                "agents": agents,
            })

        return {
            "total_departments": len(result),
            "departments": result,
        }

    def get_tasks(self):
        """Return sanitized task information and workload statistics."""

        tasks = self._get_tasks()

        return {
            "total_tasks": len(tasks),
            "status_counts": self._count_status(tasks),
            "overdue_count": sum(
                1 for task in tasks if task.get("is_overdue")
            ),
            "tasks": [
                self._sanitize_task(task)
                for task in tasks
            ],
        }

    def get_health(self):
        """Return monitoring health and sanitized incidents."""

        monitoring = self.monitoring_engine.get_status()
        incidents = self._get_incidents()

        return {
            "monitoring": monitoring,
            "total_incidents": len(incidents),
            "incident_status_counts": self._count_status(
                incidents
            ),
            "incident_severity_counts": dict(
                Counter(
                    incident.get("severity", "unknown")
                    for incident in incidents
                )
            ),
            "incidents": [
                self._sanitize_incident(incident)
                for incident in incidents
            ],
        }

    def get_overview(self):
        """Return the aggregated Virtual Office overview."""

        agents = self._get_agents()
        tasks = self._get_tasks()
        incidents = self._get_incidents()
        monitoring = self.monitoring_engine.get_status()

        return {
            "agent_summary": {
                "total": len(agents),
                "status_counts": self._count_status(agents),
            },
            "task_summary": {
                "total": len(tasks),
                "status_counts": self._count_status(tasks),
                "overdue": sum(
                    1 for task in tasks
                    if task.get("is_overdue")
                ),
            },
            "incident_summary": {
                "total": len(incidents),
                "status_counts": self._count_status(incidents),
                "severity_counts": dict(
                    Counter(
                        item.get("severity", "unknown")
                        for item in incidents
                    )
                ),
            },
            "monitoring": monitoring,
        }