
import sqlite3
from uuid import uuid4
from datetime import datetime, timezone

from app.database import get_connection


def utc_now():
    return datetime.now(timezone.utc).isoformat()


def _authorize(actor, authorization, permission):
    if actor is None or authorization is None:
        raise PermissionError(
            "Actor and authorization are required."
        )

    authorization.require_permission(
        actor,
        permission,
    )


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

                CHECK (
                    severity IN (
                        'LOW',
                        'MEDIUM',
                        'HIGH',
                        'CRITICAL'
                    )
                ),

                CHECK (
                    status IN (
                        'OPEN',
                        'ACKNOWLEDGED',
                        'RESOLVED'
                    )
                ),

                CHECK (occurrence_count >= 1)
            )
        """)

        connection.execute("""
            CREATE INDEX IF NOT EXISTS
            idx_ai_incidents_status
            ON ai_incidents(status)
        """)

        connection.execute("""
            CREATE INDEX IF NOT EXISTS
            idx_ai_incidents_agent
            ON ai_incidents(agent_id)
        """)

        # Prevent duplicate active incidents for the same
        # agent and incident type.
        connection.execute("""
            CREATE UNIQUE INDEX IF NOT EXISTS
            idx_ai_incidents_one_active_per_type
            ON ai_incidents(agent_id, incident_type)
            WHERE status != 'RESOLVED'
        """)

        connection.commit()

    except Exception:
        connection.rollback()
        raise

    finally:
        connection.close()


def record_incident(
    *,
    actor,
    authorization,
    agent_id,
    incident_type,
    description,
    severity="MEDIUM",
):
    _authorize(
        actor,
        authorization,
        "incident.record",
    )

    if not isinstance(agent_id, str) or not agent_id.strip():
        raise ValueError("agent_id is required.")

    if (
        not isinstance(incident_type, str)
        or not incident_type.strip()
    ):
        raise ValueError("incident_type is required.")

    if (
        not isinstance(description, str)
        or not description.strip()
    ):
        raise ValueError("description is required.")

    if not isinstance(severity, str):
        raise ValueError("Invalid severity.")

    severity = severity.upper()

    valid_severities = {
        "LOW",
        "MEDIUM",
        "HIGH",
        "CRITICAL",
    }

    if severity not in valid_severities:
        raise ValueError("Invalid severity.")

    agent_id = agent_id.strip()
    incident_type = incident_type.strip()
    description = description.strip()

    connection = get_connection()

    try:
        # Serialize concurrent incident writers.
        connection.execute("BEGIN IMMEDIATE")

        now = utc_now()

        existing = connection.execute(
            """
            SELECT *
            FROM ai_incidents
            WHERE agent_id = ?
              AND incident_type = ?
              AND status != 'RESOLVED'
            LIMIT 1
            """,
            (agent_id, incident_type),
        ).fetchone()

        if existing:
            current_severity = existing["severity"]

            severity_rank = {
                "LOW": 1,
                "MEDIUM": 2,
                "HIGH": 3,
                "CRITICAL": 4,
            }

            new_severity = (
                severity
                if severity_rank[severity]
                > severity_rank[current_severity]
                else current_severity
            )

            action = (
                "severity_escalated"
                if new_severity != current_severity
                else "updated"
            )

            connection.execute(
                """
                UPDATE ai_incidents
                SET
                    last_detected_at = ?,
                    occurrence_count = occurrence_count + 1,
                    severity = ?,
                    description = ?
                WHERE incident_id = ?
                """,
                (
                    now,
                    new_severity,
                    description,
                    existing["incident_id"],
                ),
            )

            incident_id = existing["incident_id"]

        else:
            incident_id = str(uuid4())

            new_severity = severity
            action = "created"

            connection.execute(
                """
                INSERT INTO ai_incidents (
                    incident_id,
                    agent_id,
                    incident_type,
                    severity,
                    description,
                    status,
                    first_detected_at,
                    last_detected_at,
                    occurrence_count
                )
                VALUES (?, ?, ?, ?, ?, 'OPEN', ?, ?, 1)
                """,
                (
                    incident_id,
                    agent_id,
                    incident_type,
                    severity,
                    description,
                    now,
                    now,
                ),
            )

        connection.commit()

        return {
            "incident_id": incident_id,
            "action": action,
            "severity": new_severity,
        }

    except Exception:
        connection.rollback()
        raise

    finally:
        connection.close()


def list_incidents(
    *,
    actor,
    authorization,
    status=None,
):
    _authorize(
        actor,
        authorization,
        "incident.list",
    )

    connection = get_connection()

    try:
        if status is not None:
            if not isinstance(status, str):
                raise ValueError("Invalid incident status.")

            status = status.upper()

            valid_statuses = {
                "OPEN",
                "ACKNOWLEDGED",
                "RESOLVED",
            }

            if status not in valid_statuses:
                raise ValueError("Invalid incident status.")

            rows = connection.execute(
                """
                SELECT *
                FROM ai_incidents
                WHERE status = ?
                ORDER BY last_detected_at DESC
                """,
                (status,),
            ).fetchall()

        else:
            rows = connection.execute(
                """
                SELECT *
                FROM ai_incidents
                ORDER BY last_detected_at DESC
                """
            ).fetchall()

        return [dict(row) for row in rows]

    finally:
        connection.close()


def acknowledge_incident(
    incident_id,
    *,
    actor,
    authorization,
):
    _authorize(
        actor,
        authorization,
        "incident.resolve",
    )

    if not isinstance(incident_id, str) or not incident_id.strip():
        raise ValueError("incident_id is required.")

    incident_id = incident_id.strip()
    connection = get_connection()

    try:
        connection.execute(
            """
            UPDATE ai_incidents
            SET status = 'ACKNOWLEDGED'
            WHERE incident_id = ?
              AND status = 'OPEN'
            """,
            (incident_id,),
        )

        row = connection.execute(
            """
            SELECT *
            FROM ai_incidents
            WHERE incident_id = ?
            """,
            (incident_id,),
        ).fetchone()

        connection.commit()

        return dict(row) if row else None

    except Exception:
        connection.rollback()
        raise

    finally:
        connection.close()


def resolve_incident(
    incident_id,
    *,
    actor,
    authorization,
):
    _authorize(
        actor,
        authorization,
        "incident.resolve",
    )

    if not isinstance(incident_id, str) or not incident_id.strip():
        raise ValueError("incident_id is required.")

    incident_id = incident_id.strip()
    connection = get_connection()

    try:
        connection.execute(
            """
            UPDATE ai_incidents
            SET
                status = 'RESOLVED',
                resolved_at = ?
            WHERE incident_id = ?
              AND status != 'RESOLVED'
            """,
            (
                utc_now(),
                incident_id,
            ),
        )

        row = connection.execute(
            """
            SELECT *
            FROM ai_incidents
            WHERE incident_id = ?
            """,
            (incident_id,),
        ).fetchone()

        connection.commit()

        return dict(row) if row else None

    except Exception:
        connection.rollback()
        raise

    finally:
        connection.close()