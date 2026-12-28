
import json
import sqlite3

from datetime import datetime, timedelta, timezone

from app.database import get_connection
from app.auth.security import (
    hash_password,
    verify_password,
    generate_session_token,
    generate_csrf_token,
    hash_token,
    password_needs_rehash,
)


IDLE_TIMEOUT_MINUTES = 30
ABSOLUTE_TIMEOUT_HOURS = 12
MAX_FAILED_ATTEMPTS = 5
LOGIN_WINDOW_MINUTES = 15


def utc_now():
    return datetime.now(timezone.utc)


def timestamp(value=None):
    return (value or utc_now()).isoformat()


def audit_event(
    connection,
    event_type,
    actor_user_id=None,
    target_user_id=None,
    details=None,
    ip_address=None,
    user_agent=None,
):
    connection.execute(
        """
        INSERT INTO auth_audit_logs (
            actor_user_id,
            event_type,
            target_user_id,
            details_json,
            ip_address,
            user_agent,
            created_at
        )
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (
            actor_user_id,
            event_type,
            target_user_id,
            json.dumps(details or {}),
            ip_address,
            user_agent,
            timestamp(),
        ),
    )


def create_user(
    username,
    display_name,
    password,
    role="staff",
):
    username = username.strip().lower()
    display_name = display_name.strip()
    role = role.lower()

    if not username or not display_name:
        raise ValueError("Username and display name are required.")

    if len(username) > 80:
        raise ValueError("Username is too long.")

    if len(display_name) > 120:
        raise ValueError("Display name is too long.")

    if role not in {"admin", "manager", "staff", "viewer"}:
        raise ValueError("Invalid user role.")

    password_hash = hash_password(password)
    now = timestamp()

    connection = get_connection()

    try:
        cursor = connection.execute(
            """
            INSERT INTO auth_users (
                username,
                display_name,
                password_hash,
                role,
                is_active,
                created_at,
                updated_at,
                password_changed_at
            )
            VALUES (?, ?, ?, ?, 1, ?, ?, ?)
            """,
            (
                username,
                display_name,
                password_hash,
                role,
                now,
                now,
                now,
            ),
        )

        user_id = cursor.lastrowid

        audit_event(
            connection,
            "user_created",
            target_user_id=user_id,
            details={"username": username, "role": role},
        )

        connection.commit()
        return get_user_by_id(user_id)

    except sqlite3.IntegrityError as exc:
        connection.rollback()
        raise ValueError("Username already exists.") from exc

    finally:
        connection.close()


def get_user_by_id(user_id):
    connection = get_connection()

    try:
        row = connection.execute(
            """
            SELECT id, username, display_name, role,
                   is_active, created_at, updated_at
            FROM auth_users
            WHERE id = ?
            """,
            (user_id,),
        ).fetchone()

        return dict(row) if row else None

    finally:
        connection.close()


def get_user_by_username(username):
    connection = get_connection()

    try:
        row = connection.execute(
            """
            SELECT *
            FROM auth_users
            WHERE username = ?
            """,
            (username.strip().lower(),),
        ).fetchone()

        return dict(row) if row else None

    finally:
        connection.close()


def _record_login_attempt(
    connection,
    username,
    ip_address,
    successful,
):
    connection.execute(
        """
        INSERT INTO auth_login_attempts (
            username,
            ip_address,
            attempted_at,
            successful
        )
        VALUES (?, ?, ?, ?)
        """,
        (
            username,
            ip_address,
            timestamp(),
            int(successful),
        ),
    )


def _is_login_blocked(connection, username, ip_address):
    cutoff = timestamp(
        utc_now() - timedelta(minutes=LOGIN_WINDOW_MINUTES)
    )

    row = connection.execute(
        """
        SELECT COUNT(*) AS failures
        FROM auth_login_attempts
        WHERE username = ?
          AND ip_address = ?
          AND successful = 0
          AND attempted_at >= ?
        """,
        (username, ip_address, cutoff),
    ).fetchone()

    return row["failures"] >= MAX_FAILED_ATTEMPTS


def authenticate_user(
    username,
    password,
    ip_address="unknown",
    user_agent=None,
):
    if not isinstance(username, str) or not isinstance(password, str):
        return None

    username = username.strip().lower()
    ip_address = ip_address or "unknown"

    if not username or len(username) > 80:
        return None

    connection = get_connection()

    try:
        connection.execute(
            """
            DELETE FROM auth_login_attempts
            WHERE attempted_at < ?
            """,
            (
                timestamp(utc_now() - timedelta(hours=24)),
            ),
        )

        if _is_login_blocked(connection, username, ip_address):
            audit_event(
                connection,
                "login_rate_limited",
                details={"username": username},
                ip_address=ip_address,
                user_agent=user_agent,
            )
            connection.commit()
            return None

        row = connection.execute(
            """
            SELECT *
            FROM auth_users
            WHERE username = ?
            """,
            (username,),
        ).fetchone()

        if not row:
            _record_login_attempt(
                connection,
                username,
                ip_address,
                False,
            )
            audit_event(
                connection,
                "login_failed",
                details={"username": username},
                ip_address=ip_address,
                user_agent=user_agent,
            )
            connection.commit()
            return None

        user = dict(row)

        password_valid = verify_password(
            password,
            user["password_hash"],
        )

        if not password_valid or not user["is_active"]:
            _record_login_attempt(
                connection,
                username,
                ip_address,
                False,
            )
            audit_event(
                connection,
                "login_failed",
                target_user_id=user["id"],
                details={"username": username},
                ip_address=ip_address,
                user_agent=user_agent,
            )
            connection.commit()
            return None

        _record_login_attempt(
            connection,
            username,
            ip_address,
            True,
        )

        if password_needs_rehash(user["password_hash"]):
            connection.execute(
                """
                UPDATE auth_users
                SET password_hash = ?, updated_at = ?
                WHERE id = ?
                """,
                (
                    hash_password(password),
                    timestamp(),
                    user["id"],
                ),
            )

        audit_event(
            connection,
            "login_success",
            actor_user_id=user["id"],
            target_user_id=user["id"],
            ip_address=ip_address,
            user_agent=user_agent,
        )

        connection.commit()

        return {
            "id": user["id"],
            "username": user["username"],
            "display_name": user["display_name"],
            "role": user["role"],
            "is_active": bool(user["is_active"]),
        }

    finally:
        connection.close()


def create_session(
    user_id,
    ip_address=None,
    user_agent=None,
):
    session_token = generate_session_token()
    csrf_token = generate_csrf_token()

    now = utc_now()

    connection = get_connection()

    try:
        user = connection.execute(
            """
            SELECT id, is_active
            FROM auth_users
            WHERE id = ?
            """,
            (user_id,),
        ).fetchone()

        if not user or not user["is_active"]:
            raise ValueError("Active user account required.")

        connection.execute(
            """
            INSERT INTO auth_sessions (
                token_hash,
                user_id,
                csrf_token_hash,
                created_at,
                last_seen_at,
                expires_at,
                ip_address,
                user_agent
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                hash_token(session_token),
                user_id,
                hash_token(csrf_token),
                timestamp(now),
                timestamp(now),
                timestamp(
                    now + timedelta(hours=ABSOLUTE_TIMEOUT_HOURS)
                ),
                ip_address,
                user_agent,
            ),
        )

        connection.commit()

        return {
            "session_token": session_token,
            "csrf_token": csrf_token,
        }

    except Exception:
        connection.rollback()
        raise

    finally:
        connection.close()


def get_session(session_token):
    if not isinstance(session_token, str) or not session_token:
        return None

    connection = get_connection()

    try:
        now = utc_now()

        row = connection.execute(
            """
            SELECT
                s.token_hash,
                s.user_id,
                s.csrf_token_hash,
                s.created_at,
                s.last_seen_at,
                s.expires_at,
                u.username,
                u.display_name,
                u.role,
                u.is_active
            FROM auth_sessions s
            JOIN auth_users u ON u.id = s.user_id
            WHERE s.token_hash = ?
              AND s.revoked_at IS NULL
            """,
            (hash_token(session_token),),
        ).fetchone()

        if not row or not row["is_active"]:
            return None

        idle_expiry = (
            datetime.fromisoformat(row["last_seen_at"])
            + timedelta(minutes=IDLE_TIMEOUT_MINUTES)
        )

        absolute_expiry = datetime.fromisoformat(
            row["expires_at"]
        )

        if now >= idle_expiry or now >= absolute_expiry:
            connection.execute(
                """
                UPDATE auth_sessions
                SET revoked_at = ?
                WHERE token_hash = ?
                """,
                (
                    timestamp(now),
                    row["token_hash"],
                ),
            )
            connection.commit()
            return None

        connection.execute(
            """
            UPDATE auth_sessions
            SET last_seen_at = ?
            WHERE token_hash = ?
            """,
            (
                timestamp(now),
                row["token_hash"],
            ),
        )

        connection.commit()

        return dict(row)

    finally:
        connection.close()


def verify_csrf_token(session, csrf_token):
    from app.auth.security import verify_token_hash

    if not session or not csrf_token:
        return False

    return verify_token_hash(
        csrf_token,
        session["csrf_token_hash"],
    )


def revoke_session(session_token):
    if not isinstance(session_token, str) or not session_token:
        return False

    connection = get_connection()

    try:
        cursor = connection.execute(
            """
            UPDATE auth_sessions
            SET revoked_at = ?
            WHERE token_hash = ?
              AND revoked_at IS NULL
            """,
            (
                timestamp(),
                hash_token(session_token),
            ),
        )

        connection.commit()
        return cursor.rowcount == 1

    finally:
        connection.close()


def change_password(user_id, current_password, new_password):
    connection = get_connection()

    try:
        row = connection.execute(
            """
            SELECT password_hash
            FROM auth_users
            WHERE id = ? AND is_active = 1
            """,
            (user_id,),
        ).fetchone()

        if not row or not verify_password(
            current_password,
            row["password_hash"],
        ):
            raise ValueError("Current password is incorrect.")

        new_hash = hash_password(new_password)
        now = timestamp()

        connection.execute(
            """
            UPDATE auth_users
            SET password_hash = ?,
                password_changed_at = ?,
                updated_at = ?
            WHERE id = ?
            """,
            (new_hash, now, now, user_id),
        )

        # Revoke all existing sessions after password change.
        connection.execute(
            """
            UPDATE auth_sessions
            SET revoked_at = ?
            WHERE user_id = ?
              AND revoked_at IS NULL
            """,
            (now, user_id),
        )

        audit_event(
            connection,
            "password_changed",
            actor_user_id=user_id,
            target_user_id=user_id,
        )

        connection.commit()

    except Exception:
        connection.rollback()
        raise

    finally:
        connection.close()
