import time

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

    def run(self, task):
        self.calls += 1
        return MockResult()


supervisor = MockSupervisor()

engine = MonitoringEngine(
    supervisor=supervisor,
    interval_seconds=2,
)

print("\n========== START MONITORING ==========")
print("Started:", engine.start())
print("Duplicate start:", engine.start())

time.sleep(5)

print("\n========== MONITORING STATUS ==========")
print(engine.get_status())

print("\n========== STOP MONITORING ==========")
print("Stopped:", engine.stop())

print("\n========== FINAL STATUS ==========")
print(engine.get_status())
print("Mock Supervisor calls:", supervisor.calls)
