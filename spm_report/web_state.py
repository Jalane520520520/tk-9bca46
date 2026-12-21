"""What the web layer shares: the open session state, the one clock, constants."""

from __future__ import annotations

import dataclasses
import datetime
import secrets
from typing import Any, Dict, Optional, Tuple

from spm_report import auth


@dataclasses.dataclass(frozen=True)
class Login:
    name: str
    role: str
    stamp: str  # the account's password hash when it logged in: see session()
    started: datetime.datetime


LOGINS: Dict[str, Login] = {}  # by the token in the browser's cookie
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


def _stamp(name: str) -> str:
    """The account's password hash: it changes whenever the password is set."""
    return auth.load()["users"].get(name, {}).get("hash", "")


def start_session(name: str, role: str, now: datetime.datetime) -> str:
    """A new login for the account; returns its token."""
    token = secrets.token_urlsafe(16)
    LOGINS[token] = Login(name, role, _stamp(name), now)
    return token


def session(token: str, now: datetime.datetime) -> Optional[Tuple[str, str]]:
    """The (name, role) a token logs in as. None, and the login ends, when the
    account was deleted or renamed, its password or role changed by any way (the
    web page, a certificate, the command line), or the login is older than the limit
    or dated after now (a clock set back)."""
    login = LOGINS.get(token)
    if login is None:
        return None
    account = auth.load()["users"].get(login.name, {})
    age = now - login.started
    if (
        account.get("hash") != login.stamp
        or account.get("role") != login.role
        or not datetime.timedelta(0)
        <= age
        < datetime.timedelta(seconds=KEEP_LOGIN_SECONDS)
    ):
        end_session(token)
        return None
    return login.name, login.role


def keep_session(token: str) -> None:
    """The Admin set their own password: this login stays, their others end."""
    login = LOGINS.get(token)
    if login:
        LOGINS[token] = dataclasses.replace(login, stamp=_stamp(login.name))


def end_session(token: str) -> None:
    LOGINS.pop(token, None)
    SUDO.pop(token, None)
