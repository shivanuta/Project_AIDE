
from datetime import timedelta

import pytest

from app.auth.models import initialize_auth_tables
from app.auth.service import (
    authenticate_user,
    create_session,
    get_session,
    revoke_session,
    verify_csrf_token,
    change_password,
    timestamp,
    utc_now,
)


@pytest.fixture
def auth_database(tmp_path, monkeypatch):
    from app import database

    monkeypatch.setattr(
        database,
        "DB_PATH",
        tmp_path / "test_auth.db",
    )

    initialize_auth_tables()


def test_login_with_correct_password(auth_database):
    from app.auth.service import create_user

    create_user(
        "testadmin",
        "Test Admin",
        "Test-Admin-Password-2026!",
        "admin",
    )

    user = authenticate_user(
        "testadmin",
        "Test-Admin-Password-2026!",
        "127.0.0.1",
    )

    assert user is not None
    assert user["username"] == "testadmin"
    assert user["role"] == "admin"


def test_login_rejects_wrong_password(auth_database):
    from app.auth.service import create_user

    create_user(
        "testuser",
        "Test User",
        "Correct-Password-2026!",
    )

    user = authenticate_user(
        "testuser",
        "Wrong-Password-2026!",
        "127.0.0.1",
    )

    assert user is None


def test_session_creation_and_validation(auth_database):
    from app.auth.service import create_user

    user = create_user(
        "sessionuser",
        "Session User",
        "Session-Password-2026!",
    )

    session = create_session(user["id"])

    stored_session = get_session(
        session["session_token"]
    )

    assert stored_session is not None
    assert stored_session["username"] == "sessionuser"

    assert verify_csrf_token(
        stored_session,
        session["csrf_token"],
    )


def test_session_revocation(auth_database):
    from app.auth.service import create_user

    user = create_user(
        "logoutuser",
        "Logout User",
        "Logout-Password-2026!",
    )

    session = create_session(user["id"])

    assert revoke_session(session["session_token"]) is True

    assert get_session(session["session_token"]) is None


def test_password_change_revokes_sessions(auth_database):
    from app.auth.service import create_user

    user = create_user(
        "passworduser",
        "Password User",
        "Old-Password-2026!",
    )

    session = create_session(user["id"])

    change_password(
        user["id"],
        "Old-Password-2026!",
        "New-Password-2026!",
    )

    assert get_session(session["session_token"]) is None

    authenticated = authenticate_user(
        "passworduser",
        "New-Password-2026!",
        "127.0.0.1",
    )

    assert authenticated is not None


def test_login_throttling(auth_database):
    from app.auth.service import create_user

    create_user(
        "limiteduser",
        "Limited User",
        "Valid-Password-2026!",
    )

    for _ in range(5):
        assert authenticate_user(
            "limiteduser",
            "Wrong-Password-2026!",
            "127.0.0.1",
        ) is None

    # Sixth attempt is rate-limited.
    assert authenticate_user(
        "limiteduser",
        "Valid-Password-2026!",
        "127.0.0.1",
    ) is None


def test_idle_session_timeout(auth_database):
    from app.auth.service import create_user
    from app.database import get_connection

    user = create_user(
        "idleuser",
        "Idle User",
        "Idle-Session-Password-2026!",
    )
    session = create_session(user["id"])

    connection = get_connection()
    try:
        connection.execute(
            """
            UPDATE auth_sessions
            SET last_seen_at = ?
            WHERE user_id = ?
            """,
            (
                timestamp(utc_now() - timedelta(minutes=31)),
                user["id"],
            ),
        )
        connection.commit()
    finally:
        connection.close()

    assert get_session(session["session_token"]) is None


def test_absolute_session_timeout(auth_database):
    from app.auth.service import create_user
    from app.database import get_connection

    user = create_user(
        "absoluteuser",
        "Absolute User",
        "Absolute-Session-Password-2026!",
    )
    session = create_session(user["id"])

    connection = get_connection()
    try:
        connection.execute(
            """
            UPDATE auth_sessions
            SET expires_at = ?
            WHERE user_id = ?
            """,
            (
                timestamp(utc_now() - timedelta(seconds=1)),
                user["id"],
            ),
        )
        connection.commit()
    finally:
        connection.close()

    assert get_session(session["session_token"]) is None


def test_inactive_user_session_rejected(auth_database):
    from app.auth.service import create_user
    from app.database import get_connection

    user = create_user(
        "inactiveuser",
        "Inactive User",
        "Inactive-User-Password-2026!",
    )
    session = create_session(user["id"])

    connection = get_connection()
    try:
        connection.execute(
            """
            UPDATE auth_users
            SET is_active = 0
            WHERE id = ?
            """,
            (user["id"],),
        )
        connection.commit()
    finally:
        connection.close()

    assert get_session(session["session_token"]) is None


def test_role_change_applies_to_existing_session(auth_database):
    from app.auth.service import create_user
    from app.database import get_connection

    user = create_user(
        "rolechangeuser",
        "Role Change User",
        "Role-Change-Password-2026!",
        "manager",
    )

    session = create_session(user["id"])

    connection = get_connection()
    try:
        connection.execute(
            """
            UPDATE auth_users
            SET role = 'viewer'
            WHERE id = ?
            """,
            (user["id"],),
        )
        connection.commit()
    finally:
        connection.close()

    updated_session = get_session(session["session_token"])

    assert updated_session is not None
    assert updated_session["role"] == "viewer"
def test_inactive_user_login_rejected(auth_database):
    from app.auth.service import create_user
    from app.database import get_connection

    user = create_user(
        "inactive_login_user",
        "Inactive Login User",
        "Inactive-Login-Password-2026!",
    )

    connection = get_connection()
    try:
        connection.execute(
            """
            UPDATE auth_users
            SET is_active = 0
            WHERE id = ?
            """,
            (user["id"],),
        )
        connection.commit()
    finally:
        connection.close()

    authenticated = authenticate_user(
        "inactive_login_user",
        "Inactive-Login-Password-2026!",
        "127.0.0.1",
    )

    assert authenticated is None
def test_password_hash_rehashed_after_successful_login(auth_database):
    from app.auth.service import create_user
    from app.auth.security import hash_password, verify_password
    from app.database import get_connection

    password = "Rehash-Test-Password-2026!"

    user = create_user(
        "rehash_test_user",
        "Rehash Test User",
        password,
    )

    # Replace the current hash with a valid hash using weaker settings.
    from argon2 import PasswordHasher

    old_hasher = PasswordHasher(
        time_cost=1,
        memory_cost=1024,
        parallelism=1,
    )

    old_hash = old_hasher.hash(password)

    connection = get_connection()
    try:
        connection.execute(
            """
            UPDATE auth_users
            SET password_hash = ?
            WHERE id = ?
            """,
            (old_hash, user["id"]),
        )
        connection.commit()
    finally:
        connection.close()

    # Login should automatically upgrade the old hash.
    authenticated = authenticate_user(
        "rehash_test_user",
        password,
        "127.0.0.1",
    )

    assert authenticated is not None

    connection = get_connection()
    try:
        row = connection.execute(
            """
            SELECT password_hash
            FROM auth_users
            WHERE id = ?
            """,
            (user["id"],),
        ).fetchone()
    finally:
        connection.close()

    assert row["password_hash"] != old_hash
    assert verify_password(password, row["password_hash"])