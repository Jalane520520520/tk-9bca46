"""What the web layer shares: the open session state, the one clock, constants."""

from __future__ import annotations

import dataclasses
import datetime
import secrets
import threading
from typing import Any, Dict, Optional, Tuple

from spm_report import auth


@dataclasses.dataclass(frozen=True)
class Login:
    name: str
    role: str
    password_hash: str  # a later password change shows as a different hash
    started: datetime.datetime


LOGINS: Dict[str, Login] = {}  # by the token in the browser's cookie
_LOCK = threading.Lock()  # a login is changed by one request at a time
SUDO = {}
SUDO_SECONDS = 2 * 3600
KEEP_LOGIN_SECONDS = 30 * 24 * 3600
TRIAL_CHOICES = (3, 7)
PREVIEW_MAX_PAGES = 30
STATE: Dict[str, Any] = {"source": None, "settings": None}

FAULT = "程序出错了，这次操作没有完成。请重试；仍然出错，请将本机 desktop.log 交给供应商检查。"


def is_trial(user) -> bool:
    return (
        bool(user)
        and auth.trial_left(auth.load()["users"].get(user[0], {})) is not None
    )


def close_source() -> None:
    """Let go of the data source's connection, when it has one to close."""
    close = getattr(STATE.get("source"), "close", None)
    if close:
        close()


def password_hash(name: str) -> str:
    """The account's password hash as the accounts file holds it now."""
    return auth.load()["users"].get(name, {}).get("hash", "")


def start_session(login: Login) -> str:
    """A new login; returns its token. The caller read login.password_hash before
    it checked the password, so a reset in between ends this login too."""
    token = secrets.token_urlsafe(16)
    with _LOCK:
        LOGINS[token] = login
    return token


def session(
    token: str, now: datetime.datetime, accounts: Dict[str, dict]
) -> Optional[Tuple[str, str]]:
    """The (name, role) a token logs in as, `accounts` being the accounts file's
    users. None, and the login ends, when the account was deleted or renamed, its
    password or role changed by any way (the web page, a certificate, the command
    line), or the login is older than the limit or dated after now (a clock set
    back)."""
    login = LOGINS.get(token)
    if login is None:
        return None
    account = accounts.get(login.name, {})
    if (
        account.get("hash") != login.password_hash
        or account.get("role") != login.role
        or not _is_current(login, now)
    ):
        end_session(token)
        return None
    return login.name, login.role


def _is_current(login: Login, now: datetime.datetime) -> bool:
    age = now - login.started
    return (
        datetime.timedelta(0)
        <= age
        < datetime.timedelta(seconds=KEEP_LOGIN_SECONDS)
    )


def keep_session(token: str) -> None:
    """The Admin set their own password: this login stays, their others end."""
    with _LOCK:
        login = LOGINS.get(token)
        if login:
            LOGINS[token] = dataclasses.replace(
                login, password_hash=password_hash(login.name)
            )


def end_session(token: str) -> None:
    with _LOCK:
        LOGINS.pop(token, None)
        SUDO.pop(token, None)
