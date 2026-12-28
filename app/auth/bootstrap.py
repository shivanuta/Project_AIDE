
from getpass import getpass

from app.auth.models import initialize_auth_tables
from app.auth.service import create_user
from app.database import get_connection


def main():
    initialize_auth_tables()

    connection = get_connection()

    try:
        count = connection.execute(
            "SELECT COUNT(*) AS total FROM auth_users"
        ).fetchone()["total"]
    finally:
        connection.close()

    if count:
        print("Bootstrap refused: user accounts already exist.")
        return

    username = input("Admin username: ").strip()
    display_name = input("Admin display name: ").strip()

    password = getpass("Admin password (minimum 14 characters): ")
    confirmation = getpass("Confirm admin password: ")

    if password != confirmation:
        print("Passwords do not match.")
        return

    try:
        user = create_user(
            username=username,
            display_name=display_name,
            password=password,
            role="admin",
        )
    except (ValueError, Exception) as exc:
        print(f"Admin creation failed: {exc}")
        return

    print(f"Admin account created successfully: {user['username']}")


if __name__ == "__main__":
    main()
