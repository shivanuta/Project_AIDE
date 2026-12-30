
import pytest

from app.auth.security import has_permission


@pytest.mark.parametrize(
    "role, permission, expected",
    [
        # Admin
        ("admin", "products.read", True),
        ("admin", "company.manage", True),
        ("admin", "supervisor.manage", True),
        ("admin", "office.read", True),

        # Manager
        ("manager", "products.read", True),
        ("manager", "products.pricing.manage", True),
        ("manager", "company.manage", True),
        ("manager", "supervisor.manage", True),
        ("manager", "incidents.manage", True),
        ("manager", "office.read", True),

        # Staff
        ("staff", "products.read", True),
        ("staff", "ai_tools.use", True),
        ("staff", "products.manage", False),
        ("staff", "company.manage", False),
        ("staff", "supervisor.manage", False),
        ("staff", "incidents.manage", False),
        ("staff", "office.read", False),

        # Viewer
        ("viewer", "products.read", True),
        ("viewer", "company.read", True),
        ("viewer", "ai_tools.use", False),
        ("viewer", "products.manage", False),
        ("viewer", "company.manage", False),
        ("viewer", "supervisor.read", False),
        ("viewer", "office.read", False),

        # Invalid role and permission
        ("unknown", "products.read", False),
        ("admin", "", False),
    ],
)
def test_role_permission_matrix(role, permission, expected):
    assert has_permission(role, permission) is expected


@pytest.mark.parametrize(
    "invalid_role",
    [
        None,
        [],
        {},
        123,
        True,
        ("admin",),
    ],
)
def test_malformed_roles_are_denied(invalid_role):
    assert has_permission(
        invalid_role,
        "products.read",
    ) is False


@pytest.mark.parametrize(
    "invalid_permission",
    [
        None,
        "",
        [],
        {},
        123,
    ],
)
def test_malformed_permissions_are_denied(invalid_permission):
    assert has_permission(
        "admin",
        invalid_permission,
    ) is False