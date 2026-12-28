
import sqlite3

from app.database import get_connection


def initialize_auth_tables():
    """Create authentication and security audit tables."""

    connection = get_connection()

    try:
        connection.executescript("""
            CREATE TABLE IF NOT EXISTS auth_users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT NOT NULL UNIQUE COLLATE NOCASE,
                display_name TEXT NOT NULL,
                password_hash TEXT NOT NULL,
                role TEXT NOT NULL DEFAULT 'staff',
                is_active INTEGER NOT NULL DEFAULT 1,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                password_changed_at TEXT NOT NULL,

                CHECK (
                    role IN (
                        'admin',
                        'manager',
                        'staff',
                        'viewer'
                    )
                ),

                CHECK (is_active IN (0, 1))
            );

            CREATE TABLE IF NOT EXISTS auth_sessions (
                token_hash TEXT PRIMARY KEY,
                user_id INTEGER NOT NULL,
                csrf_token_hash TEXT NOT NULL,
                created_at TEXT NOT NULL,
                last_seen_at TEXT NOT NULL,
                expires_at TEXT NOT NULL,
                revoked_at TEXT,
                ip_address TEXT,
                user_agent TEXT,

                FOREIGN KEY (user_id)
                    REFERENCES auth_users(id)
                    ON DELETE CASCADE
            );

            CREATE INDEX IF NOT EXISTS idx_auth_sessions_user
            ON auth_sessions(user_id);

            CREATE INDEX IF NOT EXISTS idx_auth_sessions_expiry
            ON auth_sessions(expires_at);

            CREATE TABLE IF NOT EXISTS auth_login_attempts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT NOT NULL,
                ip_address TEXT NOT NULL,
                attempted_at TEXT NOT NULL,
                successful INTEGER NOT NULL DEFAULT 0,

                CHECK (successful IN (0, 1))
            );

            CREATE INDEX IF NOT EXISTS idx_auth_login_attempts_lookup
            ON auth_login_attempts(
                username,
                ip_address,
                attempted_at
            );

            CREATE TABLE IF NOT EXISTS auth_audit_logs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                actor_user_id INTEGER,
                event_type TEXT NOT NULL,
                target_user_id INTEGER,
                details_json TEXT,
                ip_address TEXT,
                user_agent TEXT,
                created_at TEXT NOT NULL,

                FOREIGN KEY (actor_user_id)
                    REFERENCES auth_users(id)
                    ON DELETE SET NULL,

                FOREIGN KEY (target_user_id)
                    REFERENCES auth_users(id)
                    ON DELETE SET NULL
            );

            CREATE INDEX IF NOT EXISTS idx_auth_audit_created
            ON auth_audit_logs(created_at);

            CREATE INDEX IF NOT EXISTS idx_auth_audit_actor
            ON auth_audit_logs(actor_user_id);
        """)

        connection.commit()

    except sqlite3.Error:
        connection.rollback()
        raise

    finally:
        connection.close()