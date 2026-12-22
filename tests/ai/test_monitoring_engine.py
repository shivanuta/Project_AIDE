import threading

import pytest

from app.ai.monitoring.monitoring_engine import MonitoringEngine


class MockResult:
    def to_dict(self):
        return {
            "status": "completed",
            "data": {
                "health_status": "healthy"
            }
        }


class MockSupervisor:
    def __init__(self):
        self.calls = 0
        self.called_event = threading.Event()

    def run(self, task):
        self.calls += 1
        self.called_event.set()
        return MockResult()


class FailingSupervisor:
    def run(self, task):
        raise RuntimeError("Supervisor failed")


def test_monitor_once_success():
    supervisor = MockSupervisor()

    engine = MonitoringEngine(
        supervisor=supervisor,
        interval_seconds=30,
    )

    report = engine.monitor_once()

    assert report["status"] == "completed"
    assert report["data"]["health_status"] == "healthy"
    assert engine.total_checks == 1
    assert engine.total_errors == 0
    assert engine.last_check_at is not None
    assert engine.last_report == report
    assert supervisor.calls == 1


def test_monitor_once_handles_supervisor_error():
    engine = MonitoringEngine(
        supervisor=FailingSupervisor(),
        interval_seconds=30,
    )

    report = engine.monitor_once()

    assert report["status"] == "monitoring_error"
    assert engine.total_checks == 0
    assert engine.total_errors == 1
    assert engine.last_check_at is None


def test_monitoring_start_and_duplicate_start():
    supervisor = MockSupervisor()

    engine = MonitoringEngine(
        supervisor=supervisor,
        interval_seconds=30,
    )

    assert engine.start() is True

    # Wait for the background thread to perform its first check.
    assert supervisor.called_event.wait(timeout=2) is True

    # The existing monitoring thread should still be running.
    assert engine.start() is False

    assert engine.stop() is True

    assert supervisor.calls == 1
    assert engine.get_status()["running"] is False


def test_monitoring_stop_when_not_started():
    supervisor = MockSupervisor()

    engine = MonitoringEngine(
        supervisor=supervisor,
        interval_seconds=30,
    )

    assert engine.stop() is False
    assert engine.get_status()["running"] is False


def test_monitoring_rejects_invalid_interval():
    supervisor = MockSupervisor()

    with pytest.raises(ValueError):
        MonitoringEngine(
            supervisor=supervisor,
            interval_seconds=0,
        )
