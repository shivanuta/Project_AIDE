
from datetime import datetime, timezone

from app.ai.core.base_agent import BaseAgent
from app.ai.monitoring.incident_manager import (
    record_incident,
    list_incidents,
    resolve_incident,
)


class SupervisorAgent(BaseAgent):
    """Independent monitoring and incident management agent."""

    WARNING_THRESHOLD_SECONDS = 300
    CRITICAL_THRESHOLD_SECONDS = 600

    def __init__(self, registry, task_manager, message_bus):
        super().__init__(
            agent_id="supervisor_agent",
            name="Supervisor Agent",
            department="Monitoring",
            description="Monitors agents, tasks and incidents.",
            capabilities=[
                "monitor_agents",
                "monitor_tasks",
                "detect_failures",
                "detect_stuck_agents",
                "detect_overdue_tasks",
                "generate_health_reports",
                "escalate_errors",
                "record_incidents",
                "resolve_completed_task_incidents",
                "resolve_recovered_agent_incidents",
            ],
        )

        self.registry = registry
        self.task_manager = task_manager
        self.message_bus = message_bus
        self.authorization = task_manager.authorization

        if self.authorization.registry is not registry:
            raise ValueError(
                "SupervisorAgent and authorization must "
                "use the same registry"
            )

    def check_agents(self):
        agents = self.registry.list_agents()

        issues = []
        monitored_agents = []

        for agent in agents:
            if agent["agent_id"] == self.agent_id:
                continue

            monitored_agents.append(agent)

            if agent["status"] == "error":
                issues.append({
                    "type": "agent_error",
                    "agent_id": agent["agent_id"],
                    "agent_name": agent["name"],
                    "message": agent.get("last_error"),
                    "severity": "HIGH",
                })

            if agent["status"] == "working":
                duration = agent.get(
                    "active_duration_seconds"
                )

                if duration is None:
                    continue

                if duration >= self.CRITICAL_THRESHOLD_SECONDS:
                    issues.append({
                        "type": "agent_stuck",
                        "agent_id": agent["agent_id"],
                        "agent_name": agent["name"],
                        "active_duration_seconds": duration,
                        "message": (
                            f"Agent has been working for "
                            f"{duration} seconds."
                        ),
                        "severity": "CRITICAL",
                    })

                elif duration >= self.WARNING_THRESHOLD_SECONDS:
                    issues.append({
                        "type": "agent_overdue",
                        "agent_id": agent["agent_id"],
                        "agent_name": agent["name"],
                        "active_duration_seconds": duration,
                        "message": (
                            f"Agent execution exceeded "
                            f"the warning threshold: "
                            f"{duration} seconds."
                        ),
                        "severity": "WARNING",
                    })

        return {
            "total_agents": len(monitored_agents),
            "agents": monitored_agents,
            "issues": issues,
        }

    def check_tasks(self):
        tasks = self.task_manager.list_tasks(actor=self)

        failed_tasks = [
            task for task in tasks
            if task["status"] == "failed"
        ]

        overdue_tasks = self.task_manager.get_overdue_tasks(
            actor=self
        )

        return {
            "total_tasks": len(tasks),
            "failed_tasks": failed_tasks,
            "failed_count": len(failed_tasks),
            "overdue_tasks": overdue_tasks,
            "overdue_count": len(overdue_tasks),
        }

    def record_issues(self, issues):
        recorded = []

        for issue in issues:
            issue_type = issue["type"]

            agent_id = issue.get(
                "agent_id",
                "unknown",
            )

            description = (
                issue.get("message")
                or issue_type
            )

            if issue_type in (
                "agent_overdue",
                "agent_stuck",
            ):
                incident_type = "agent_execution_time"
            else:
                incident_type = issue_type

            if issue_type == "task_overdue":
                incident_type = (
                    f"task_overdue:{issue['task_id']}"
                )

            if issue_type == "task_failure":
                matching_agent_error = any(
                    item.get("agent_id") == agent_id
                    and item["type"] == "agent_error"
                    for item in issues
                )

                if matching_agent_error:
                    continue

            severity = issue.get(
                "severity",
                "HIGH",
            )

            if severity == "WARNING":
                severity = "MEDIUM"

            result = record_incident(
                agent_id=agent_id,
                incident_type=incident_type,
                description=description,
                severity=severity,
                actor=self,
                authorization=self.authorization,
            )

            recorded.append({
                "incident_id": result["incident_id"],
                "action": result["action"],
                "issue": issue,
            })

        return recorded

    def resolve_recovered_agent_incidents(self):
        resolved = []

        active_incidents = (
            list_incidents(
                status="OPEN",
                actor=self,
                authorization=self.authorization,
            )
            + list_incidents(
                status="ACKNOWLEDGED",
                actor=self,
                authorization=self.authorization,
            )
        )

        recoverable_types = {
            "agent_error",
            "agent_execution_time",
        }

        for incident in active_incidents:
            if incident["incident_type"] not in recoverable_types:
                continue

            try:
                agent_info = self.registry.get(
                    incident["agent_id"]
                ).get_info()
            except KeyError:
                continue

            if agent_info["status"] != "idle":
                continue

            if agent_info["last_error"] is not None:
                continue

            last_completed_at = agent_info.get(
                "last_completed_at"
            )

            if not last_completed_at:
                continue

            try:
                completion_time = datetime.fromisoformat(
                    last_completed_at
                )

                incident_time = datetime.fromisoformat(
                    incident["last_detected_at"]
                )
            except (TypeError, ValueError):
                continue

            if completion_time <= incident_time:
                continue

            result = resolve_incident(
                incident["incident_id"],
                actor=self,
                authorization=self.authorization,
            )

            if result and result["status"] == "RESOLVED":
                resolved.append({
                    "incident_id": incident["incident_id"],
                    "agent_id": incident["agent_id"],
                    "incident_type": incident["incident_type"],
                    "status": "RESOLVED",
                })

        return resolved

    def resolve_completed_task_incidents(self):
        resolved = []

        active_incidents = (
            list_incidents(
                status="OPEN",
                actor=self,
                authorization=self.authorization,
            )
            + list_incidents(
                status="ACKNOWLEDGED",
                actor=self,
                authorization=self.authorization,
            )
        )

        for incident in active_incidents:
            incident_type = incident["incident_type"]

            if not incident_type.startswith("task_overdue:"):
                continue

            task_id = incident_type.split(":", 1)[1]

            try:
                task = self.task_manager.get_task(
                    task_id,
                    actor=self,
                )
            except KeyError:
                continue

            if task["status"] != "running":
                result = resolve_incident(
                    incident["incident_id"],
                    actor=self,
                    authorization=self.authorization,
                )

                if result:
                    resolved.append({
                        "incident_id": incident["incident_id"],
                        "task_id": task_id,
                        "task_status": task["status"],
                        "status": "RESOLVED",
                    })

        return resolved

    def escalate_issues(self, recorded_incidents):
        alerts = [
            item
            for item in recorded_incidents
            if item["action"] in (
                "created",
                "severity_escalated",
            )
        ]

        if not alerts:
            return False

        try:
            self.registry.get("main_agent")
        except KeyError:
            return False

        self.message_bus.send(
            actor=self,
            receiver_id="main_agent",
            message_type="supervisor_alert",
            content={
                "issue_count": len(alerts),
                "issues": [
                    {
                        "incident_id": item["incident_id"],
                        "incident_action": item["action"],
                        **item["issue"],
                    }
                    for item in alerts
                ],
                "reported_at": datetime.now(
                    timezone.utc
                ).isoformat(),
            },
        )

        return True

    def process(self, task: dict) -> dict:
        agent_report = self.check_agents()
        task_report = self.check_tasks()

        issues = (
            agent_report["issues"]
            + [
                {
                    "type": "task_failure",
                    "task_id": item["task_id"],
                    "agent_id": item["agent_id"],
                    "message": item.get("error"),
                    "severity": "HIGH",
                }
                for item in task_report["failed_tasks"]
            ]
            + [
                {
                    "type": "task_overdue",
                    "task_id": item["task_id"],
                    "agent_id": item["agent_id"],
                    "message": (
                        f"Task exceeded its configured timeout. "
                        f"Duration: "
                        f"{item['duration_seconds']} seconds; "
                        f"Timeout: "
                        f"{item['timeout_seconds']} seconds."
                    ),
                    "severity": (
                        "CRITICAL"
                        if item["duration_seconds"]
                        >= item["timeout_seconds"] * 2
                        else "WARNING"
                    ),
                }
                for item in task_report["overdue_tasks"]
            ]
        )

        incidents = self.record_issues(issues)
        alert_sent = self.escalate_issues(incidents)

        resolved_agent_incidents = (
            self.resolve_recovered_agent_incidents()
        )

        resolved_task_incidents = (
            self.resolve_completed_task_incidents()
        )

        resolved_incidents = (
            resolved_agent_incidents
            + resolved_task_incidents
        )

        resolved_task_ids = {
            item["task_id"]
            for item in resolved_task_incidents
        }

        if resolved_task_ids:
            issues = [
                issue
                for issue in issues
                if not (
                    issue["type"] == "task_overdue"
                    and issue["task_id"] in resolved_task_ids
                )
            ]

        critical_count = sum(
            1
            for issue in issues
            if issue.get("severity") == "CRITICAL"
        )

        health_status = (
            "critical"
            if critical_count
            else "warning"
            if issues
            else "healthy"
        )

        return {
            "supervisor": self.name,
            "checked_at": datetime.now(
                timezone.utc
            ).isoformat(),
            "health_status": health_status,
            "agent_report": agent_report,
            "task_report": task_report,
            "issues": issues,
            "incidents_recorded": incidents,
            "alert_sent": alert_sent,
            "resolved_incidents": resolved_incidents,
        }
