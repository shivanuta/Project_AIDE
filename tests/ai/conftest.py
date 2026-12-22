
import sqlite3

import pytest

from app.ai.monitoring import incident_manager


# Keep manual demonstration scripts out of pytest collection.
collect_ignore = [
    "test_main_agent_manual.py",
    "test_supervisor_manual.py",
]


@pytest.fixture
def incident_db(tmp_path, monkeypatch):
    """Give each incident test its own temporary SQLite database."""

    db_path = tmp_path / "test_incidents.db"

    def get_test_connection():
        connection = sqlite3.connect(db_path)
        connection.row_factory = sqlite3.Row
        return connection

    # Redirect incident-manager database operations.
    monkeypatch.setattr(
        incident_manager,
        "get_connection",
        get_test_connection,
    )

    incident_manager.initialize_incident_table()

    return db_path
