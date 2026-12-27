from __future__ import annotations

ADMIN = "admin"
OPERATOR = "operator"


def is_admin(user) -> bool:
    return bool(user) and user[1] == ADMIN
