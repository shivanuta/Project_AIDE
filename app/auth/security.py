
import hashlib
import hmac
import secrets

from argon2 import PasswordHasher
from argon2.exceptions import (
    InvalidHashError,
    VerificationError,
    VerifyMismatchError,
)


# Argon2id password hashing.
_password_hasher = PasswordHasher(
    time_cost=3,
    memory_cost=65536,
    parallelism=2,
    hash_len=32,
    salt_len=16,
)


# Human user roles.
ROLES = {
    "admin",
    "manager",
    "staff",
    "viewer",
}


# Central permission definitions.
ROLE_PERMISSIONS = {
    "admin": {
        "*",
    },

    "manager": {
        "products.read",
        "products.manage",
        "products.pricing.manage",
        "suppliers.read",
        "suppliers.manage",
        "purchases.read",
        "purchases.manage",
        "purchases.expenses.manage",
        "inventory.read",
        "inventory.adjust",
        "sales.read",
        "sales.create",
        "customers.read",
        "customers.manage",
        "company.read",
        "company.manage",
        "ai_tools.use",
        "supervisor.read",
        "office.read",
        "incidents.manage",
        "supervisor.manage",
    },

    "staff": {
        "products.read",
        "suppliers.read",
        "purchases.read",
        "purchases.manage",
        "inventory.read",
        "inventory.adjust",
        "sales.read",
        "sales.create",
        "customers.read",
        "customers.manage",
        "ai_tools.use",
    },

    "viewer": {
        "products.read",
        "suppliers.read",
        "purchases.read",
        "inventory.read",
        "sales.read",
        "customers.read",
        "company.read",
    },
}


def hash_password(password: str) -> str:
    """Hash a password using Argon2id."""

    if not isinstance(password, str):
        raise ValueError("Password must be a string.")

    if len(password) < 14:
        raise ValueError(
            "Password must contain at least 14 characters."
        )

    if len(password) > 1024:
        raise ValueError("Password is too long.")

    return _password_hasher.hash(password)


def verify_password(
    password: str,
    password_hash: str,
) -> bool:
    """Verify a password against its Argon2id hash."""

    if not isinstance(password, str):
        return False

    if not isinstance(password_hash, str):
        return False

    try:
        return _password_hasher.verify(
            password_hash,
            password,
        )

    except (
        VerifyMismatchError,
        VerificationError,
        InvalidHashError,
        ValueError,
        TypeError,
    ):
        return False


def password_needs_rehash(password_hash: str) -> bool:
    """Check whether the stored password hash needs updating."""

    try:
        return _password_hasher.check_needs_rehash(
            password_hash
        )
    except (InvalidHashError, TypeError):
        return True


def generate_session_token() -> str:
    """Generate a cryptographically secure session token."""

    return secrets.token_urlsafe(32)


def generate_csrf_token() -> str:
    """Generate a cryptographically secure CSRF token."""

    return secrets.token_urlsafe(32)


def hash_token(token: str) -> str:
    """Store only the SHA-256 hash of session/CSRF tokens."""

    if not isinstance(token, str) or not token:
        raise ValueError("Token cannot be empty.")

    return hashlib.sha256(
        token.encode("utf-8")
    ).hexdigest()


def verify_token_hash(
    token: str,
    expected_hash: str,
) -> bool:
    """Constant-time token hash comparison."""

    if not isinstance(token, str) or not token:
        return False

    if not isinstance(expected_hash, str) or not expected_hash:
        return False

    actual_hash = hash_token(token)

    return hmac.compare_digest(
        actual_hash,
        expected_hash,
    )


def has_permission(
    role: str,
    permission: str,
) -> bool:
    """Check whether a role has a requested permission."""

    # Reject malformed role values safely.
    if not isinstance(role, str):
        return False

    # Reject invalid permission values.
    if not isinstance(permission, str) or not permission:
        return False

    # Reject unknown roles.
    if role not in ROLES:
        return False

    permissions = ROLE_PERMISSIONS.get(role, set())

    return (
        "*" in permissions
        or permission in permissions
    )