"""The two account roles, spelled once."""

from __future__ import annotations

ADMIN = "admin"
OPERATOR = "operator"


def is_admin(user) -> bool:
    """True for a signed-in user (name, role) whose role is the Admin's."""
    return bool(user) and user[1] == ADMIN
