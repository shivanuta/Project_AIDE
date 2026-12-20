from app.database import get_connection
from app.ai.monitoring.incident_manager import (
    initialize_incident_table,
    record_incident,
    list_incidents,
)

TEST_AGENT = "test_supervisor_agent"
TEST_DESCRIPTION = "TEST ONLY - simulated monitoring failure"

# 1. Create the incident table.
initialize_incident_table()
print("Incident table initialized.")

# 2. Record the first occurrence.
first = record_incident(
    agent_id=TEST_AGENT,
    incident_type="test_failure",
    description=TEST_DESCRIPTION,
    severity="HIGH",
)
print("\nFirst occurrence:", first)

# 3. Record the same incident again.
second = record_incident(
    agent_id=TEST_AGENT,
    incident_type="test_failure",
    description=TEST_DESCRIPTION,
    severity="HIGH",
)
print("\nSecond occurrence:", second)

# 4. Verify persistence and occurrence count.
incidents = [
    item for item in list_incidents(status="OPEN")
    if item["agent_id"] == TEST_AGENT
    and item["description"] == TEST_DESCRIPTION
]

print("\n========== INCIDENT VERIFICATION ==========")
for incident in incidents:
    print(incident)

assert len(incidents) == 1, "Duplicate incident was created."
assert incidents[0]["occurrence_count"] == 2
assert first["incident_id"] == second["incident_id"]

print("\nSUCCESS: One incident, two occurrences.")

# 5. Remove only our test record.
connection = get_connection()
try:
    connection.execute(
        "DELETE FROM ai_incidents WHERE agent_id = ?",
        (TEST_AGENT,),
    )
    connection.commit()
finally:
    connection.close()

print("Test record cleaned up.")
