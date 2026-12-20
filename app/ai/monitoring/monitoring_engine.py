import logging
import threading
from datetime import datetime, timezone


logger = logging.getLogger("project_aide.monitoring")


class MonitoringEngine:
    """
    Background monitoring service for Project_AIDE.
    Periodically runs the independent Supervisor Agent.
    """

    def __init__(self, supervisor, interval_seconds=30):
        if interval_seconds < 1:
            raise ValueError("Monitoring interval must be at least 1 second.")

        self.supervisor = supervisor
        self.interval_seconds = interval_seconds

        self._stop_event = threading.Event()
        self._thread = None
        self._lock = threading.Lock()

        self.last_check_at = None
        self.last_report = None
        self.total_checks = 0
        self.total_errors = 0

    def monitor_once(self):
        """Run one Supervisor health check."""

        try:
            result = self.supervisor.run({})
            report = result.to_dict()

            self.last_check_at = datetime.now(
                timezone.utc
            ).isoformat()

            self.last_report = report
            self.total_checks += 1

            health_status = report.get("data", {}).get(
                "health_status", "unknown"
            )

            logger.info(
                "Supervisor health check completed: %s",
                health_status,
            )

            return report

        except Exception:
            self.total_errors += 1
            logger.exception("Supervisor monitoring check failed.")
            return {
                "status": "monitoring_error",
                "message": "Supervisor health check failed.",
            }

    def _monitor_loop(self):
        """Run health checks until the service is stopped."""

        logger.info("Monitoring Engine started.")

        while not self._stop_event.is_set():
            self.monitor_once()

            self._stop_event.wait(self.interval_seconds)

        logger.info("Monitoring Engine stopped.")

    def start(self):
        """Start background monitoring safely."""

        with self._lock:
            if self._thread and self._thread.is_alive():
                return False

            self._stop_event.clear()

            self._thread = threading.Thread(
                target=self._monitor_loop,
                name="ProjectAIDE-Monitor",
                daemon=True,
            )

            self._thread.start()

            return True

    def stop(self, timeout=5):
        """Stop background monitoring safely."""

        with self._lock:
            if not self._thread or not self._thread.is_alive():
                return False

            self._stop_event.set()
            thread = self._thread

        thread.join(timeout=timeout)

        return not thread.is_alive()

    def get_status(self):
        """Return monitoring service status."""

        return {
            "running": bool(
                self._thread and self._thread.is_alive()
            ),
            "interval_seconds": self.interval_seconds,
            "last_check_at": self.last_check_at,
            "total_checks": self.total_checks,
            "total_errors": self.total_errors,
        }
