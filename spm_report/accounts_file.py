"""What is inside one accounts file, and the check that tells the app's own writes from edits (ticket 75).

The accounts are sealed with secret.protect, which anyone running as the same Windows user can
open and redo. So the file also carries a check: an HMAC of the sealed text, made with a key kept
in its own file (KEY_NAME) beside it. A file opened, edited and sealed again without that key has
no valid check and is not read. A file written before the check existed (no check, and no key
file yet in its folder) is read once and gets a check at its next save.

Accounts have one Admin: the one made at setup (nothing in the app makes a second). A file with
more than one Admin was not written by the app and is not read either, so making an Operator an
Admin by any route also takes the role from the real Admin, who sees it at their next login.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import secrets
from pathlib import Path
from typing import Optional

from spm_report import secret
from spm_report.atomic import write_atomic
from spm_report.roles import ADMIN

KEY_NAME = "accounts.key"
SEALED_FIELD = "sealed"
CHECK_FIELD = "check"


class NotAccounts(ValueError):
    """Not an accounts file this app wrote: not sealed by this PC, no valid check, or roles the app never makes."""


def check_roles(data) -> dict:
    """The accounts as given, when they are shaped as the app writes them."""
    users = data.get("users") if isinstance(data, dict) else None
    if not isinstance(users, dict):
        raise NotAccounts("no accounts")
    admins = [
        n
        for n, u in users.items()
        if isinstance(u, dict) and u.get("role") == ADMIN
    ]
    if len(admins) > 1:
        raise NotAccounts("more than one Admin")
    return data


def _read_key(folder: Path) -> Optional[bytes]:
    try:
        return bytes.fromhex(
            secret.unprotect((folder / KEY_NAME).read_text("utf-8"), folder)
        )
    except FileNotFoundError:
        return None
    except (OSError, ValueError) as error:
        raise NotAccounts("key file unreadable") from error


def _key_for_writing(folder: Path) -> bytes:
    try:
        key = _read_key(folder)
    except NotAccounts:
        key = None  # a damaged key: the file it checked cannot be read anyway, so start a new one
    if key is None:
        key = secrets.token_bytes(32)
        write_atomic(folder / KEY_NAME, secret.protect(key.hex(), folder))
    return key


def _hmac_of(key: bytes, sealed: str) -> str:
    return hmac.new(key, sealed.encode("utf-8"), hashlib.sha256).hexdigest()


def unseal(outer, folder: Path) -> dict:
    """The accounts in an accounts file's JSON (`outer`) kept in `folder`."""
    try:
        sealed = outer[SEALED_FIELD]
        given = outer.get(CHECK_FIELD)
    except (KeyError, TypeError, AttributeError) as error:
        raise NotAccounts("not sealed") from error
    key = _read_key(folder)
    if key is not None or given is not None:
        if key is None or not isinstance(given, str):
            raise NotAccounts("no check")
        if not hmac.compare_digest(given, _hmac_of(key, sealed)):
            raise NotAccounts("check does not match")
    try:
        data = json.loads(secret.unprotect(sealed, folder))
    except (TypeError, AttributeError, ValueError, OSError) as error:
        raise NotAccounts("not sealed by this PC") from error
    return check_roles(data)


def sealed_text(data: dict, folder: Path) -> str:
    """The text to write as the accounts file in `folder`; makes the folder's key the first time."""
    check_roles(data)
    key = _key_for_writing(folder)
    sealed = secret.protect(json.dumps(data, ensure_ascii=False), folder)
    return json.dumps(
        {SEALED_FIELD: sealed, CHECK_FIELD: _hmac_of(key, sealed)}
    )
