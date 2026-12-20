
from datetime import datetime, timezone
from uuid import uuid4

from app.database import get_connection


def utc_now():
    return datetime.now(timezone.utc).isoformat()


def initialize_incident_table():
    connection = get_connection()

    try:
        connection.execute("""
            CREATE TABLE IF NOT EXISTS ai_incidents (
                incident_id TEXT PRIMARY KEY,
                agent_id TEXT NOT NULL,
                incident_type TEXT NOT NULL,
                severity TEXT NOT NULL DEFAULT 'MEDIUM',
                description TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'OPEN',
                first_detected_at TEXT NOT NULL,
                last_detected_at TEXT NOT NULL,
                occurrence_count INTEGER NOT NULL DEFAULT 1,
                resolved_at TEXT,
                CHECK (severity IN ('LOW', 'MEDIUM', 'HIGH', 'CRITICAL')),
                CHECK (status IN ('OPEN', 'ACKNOWLEDGED', 'RESOLVED')),
                CHECK (occurrence_count >= 1)
            )
        """)

        connection.execute("""
            CREATE INDEX IF NOT EXISTS idx_ai_incidents_status
            ON ai_incidents(status)
        """)

        connection.execute("""
            CREATE INDEX IF NOT EXISTS idx_ai_incidents_agent
            ON ai_incidents(agent_id)
        """)

        connection.commit()

    except Exception:
        connection.rollback()
        raise

    finally:
        connection.close()


def record_incident(
    agent_id,
    incident_type,
    description,
    severity="MEDIUM",
):
    if not agent_id or not incident_type or not description:
        raise ValueError("Incident details cannot be empty.")

    severity = severity.upper()

    severity_order = {
        "LOW": 1,
        "MEDIUM": 2,
        "HIGH": 3,
        "CRITICAL": 4,
    }

    if severity not in severity_order:
        raise ValueError("Invalid incident severity.")

    connection = get_connection()

    try:
        now = utc_now()

        existing = connection.execute("""
            SELECT incident_id, severity
            FROM ai_incidents
            WHERE agent_id = ?
              AND incident_type = ?
              AND status != 'RESOLVED'
            ORDER BY first_detected_at DESC
            LIMIT 1
        """, (agent_id, incident_type)).fetchone()

        if existing:
            incident_id = existing["incident_id"]
            previous_severity = existing["severity"]

            severity_escalated = (
                severity_order[severity]
                > severity_order[previous_severity]
            )

            # Never downgrade an unresolved incident.
            final_severity = (
                severity if severity_escalated
                else previous_severity
            )

            connection.execute("""
                UPDATE ai_incidents
                SET last_detected_at = ?,
                    occurrence_count = occurrence_count + 1,
                    severity = ?,
                    description = ?
                WHERE incident_id = ?
            """, (
                now,
                final_severity,
                description,
                incident_id,
            ))

            action = (
                "severity_escalated"
                if severity_escalated
                else "updated"
            )

        else:
            incident_id = str(uuid4())

            connection.execute("""
                INSERT INTO ai_incidents (
                    incident_id,
                    agent_id,
                    incident_type,
                    severity,
                    description,
                    status,
                    first_detected_at,
                    last_detected_at
                )
                VALUES (?, ?, ?, ?, ?, 'OPEN', ?, ?)
            """, (
                incident_id,
                agent_id,
                incident_type,
                severity,
                description,
                now,
                now,
            ))

            action = "created"

        connection.commit()

        return {
            "incident_id": incident_id,
            "action": action,
        }

    except Exception:
        connection.rollback()
        raise

    finally:
        connection.close()


def list_incidents(status=None):
    connection = get_connection()

    try:
        if status:
            status = status.upper()

            if status not in (
                "OPEN",
                "ACKNOWLEDGED",
                "RESOLVED",
            ):
                raise ValueError("Invalid incident status.")

            rows = connection.execute("""
                SELECT *
                FROM ai_incidents
                WHERE status = ?
                ORDER BY last_detected_at DESC
            """, (status,)).fetchall()

        else:
            rows = connection.execute("""
                SELECT *
                FROM ai_incidents
                ORDER BY last_detected_at DESC
            """).fetchall()

        return [dict(row) for row in rows]

    finally:
        connection.close()


def acknowledge_incident(incident_id):
    if not incident_id:
        raise ValueError("Incident ID cannot be empty.")

    connection = get_connection()

    try:
        cursor = connection.execute("""
            UPDATE ai_incidents
            SET status = 'ACKNOWLEDGED'
            WHERE incident_id = ?
              AND status = 'OPEN'
        """, (incident_id,))

        connection.commit()

        if cursor.rowcount == 0:
            return None

        return {
            "incident_id": incident_id,
            "status": "ACKNOWLEDGED",
        }

    except Exception:
        connection.rollback()
        raise

    finally:
        connection.close()


def resolve_incident(incident_id):
    if not incident_id:
        raise ValueError("Incident ID cannot be empty.")

    connection = get_connection()

    try:
        now = utc_now()

        cursor = connection.execute("""
            UPDATE ai_incidents
            SET status = 'RESOLVED',
                resolved_at = ?
            WHERE incident_id = ?
              AND status IN ('OPEN', 'ACKNOWLEDGED')
        """, (now, incident_id))

        connection.commit()

        if cursor.rowcount == 0:
            return None

        return {
            "incident_id": incident_id,
            "status": "RESOLVED",
            "resolved_at": now,
        }

    except Exception:
        connection.rollback()
        raise

    finally:
        connection.close()