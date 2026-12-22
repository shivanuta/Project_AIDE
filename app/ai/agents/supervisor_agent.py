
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
            ],
        )

        self.registry = registry
        self.task_manager = task_manager
        self.message_bus = message_bus

    # --------------------------------------------------
    # AGENT MONITORING
    # --------------------------------------------------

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

    # --------------------------------------------------
    # TASK MONITORING
    # --------------------------------------------------

    def check_tasks(self):
        tasks = self.task_manager.list_tasks()

        failed_tasks = [
            task for task in tasks
            if task["status"] == "failed"
        ]

        overdue_tasks = (
            self.task_manager.get_overdue_tasks()
        )

        return {
            "total_tasks": len(tasks),
            "failed_tasks": failed_tasks,
            "failed_count": len(failed_tasks),
            "overdue_tasks": overdue_tasks,
            "overdue_count": len(overdue_tasks),
        }

    # --------------------------------------------------
    # INCIDENT MANAGEMENT
    # --------------------------------------------------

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

            # Group agent overdue and stuck states
            # into the same incident.
            if issue_type in (
                "agent_overdue",
                "agent_stuck",
            ):
                incident_type = "agent_execution_time"

            else:
                incident_type = issue_type

            # Each overdue task gets its own incident.
            if issue_type == "task_overdue":
                incident_type = (
                    f"task_overdue:{issue['task_id']}"
                )

            # Avoid duplicate records for an agent
            # and its associated failed task.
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
            )

            recorded.append({
                "incident_id": result["incident_id"],
                "action": result["action"],
                "issue": issue,
            })

        return recorded

    # --------------------------------------------------
    # AUTOMATIC INCIDENT RESOLUTION
    # --------------------------------------------------

    def resolve_completed_task_incidents(self):
        resolved = []

        active_incidents = (
            list_incidents(status="OPEN")
            + list_incidents(status="ACKNOWLEDGED")
        )

        for incident in active_incidents:

            incident_type = incident["incident_type"]

            if not incident_type.startswith(
                "task_overdue:"
            ):
                continue

            task_id = incident_type.split(":", 1)[1]

            try:
                task = self.task_manager.get_task(task_id)

            except KeyError:
                # Keep the incident open if task history
                # is unavailable.
                continue

            if task["status"] != "running":

                result = resolve_incident(
                    incident["incident_id"]
                )

                if result:
                    resolved.append({
                        "incident_id": incident["incident_id"],
                        "task_id": task_id,
                        "task_status": task["status"],
                        "status": "RESOLVED",
                    })

        return resolved

    # --------------------------------------------------
    # ALERT MAIN AGENT
    # --------------------------------------------------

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

        # AgentRegistry.get() raises KeyError when
        # the requested agent is not registered.
        try:
            main_agent = self.registry.get("main_agent")
        except KeyError:
            return False

        if main_agent is None:
            return False

        self.message_bus.send(
            sender_id=self.agent_id,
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

    # --------------------------------------------------
    # SUPERVISOR MAIN PROCESS
    # --------------------------------------------------

    def process(self, task: dict) -> dict:

        # Step 1: Check all registered agents.
        agent_report = self.check_agents()

        # Step 2: Check all tasks.
        task_report = self.check_tasks()

        # Step 3: Combine detected issues.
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

        # Step 4: Record detected incidents.
        incidents = self.record_issues(issues)

        # Step 5: Escalate important incidents.
        alert_sent = self.escalate_issues(
            incidents
        )

        # Step 6: Resolve completed task incidents.
        resolved_incidents = (
            self.resolve_completed_task_incidents()
        )

        # Step 7: Remove completed-task overdue issues
        # from the current health report.
        resolved_task_ids = {
            item["task_id"]
            for item in resolved_incidents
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

        # Step 8: Determine overall health.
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

        # Step 9: Return consolidated report.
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