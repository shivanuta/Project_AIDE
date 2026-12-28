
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
