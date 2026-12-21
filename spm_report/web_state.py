"""What the web layer shares: the open session state, the one clock, constants."""

from __future__ import annotations

import datetime
import secrets
from typing import Any, Dict, Optional, Tuple

from spm_report import auth

SESSIONS: Dict[str, Tuple[str, str]] = {}  # token -> (name, role)
STARTED: Dict[str, datetime.datetime] = {}  # token -> when that login was made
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


def start_session(name: str, role: str, now: datetime.datetime) -> str:
    """A new login for the account; returns its token."""
    tok = secrets.token_urlsafe(16)
    SESSIONS[tok], STARTED[tok] = (name, role), now
    return tok


def session(tok: str, now: datetime.datetime) -> Optional[Tuple[str, str]]:
    """The (name, role) a token logs in as; None when unknown or older than the limit."""
    started = STARTED.get(tok)
    if started is None or now - started >= datetime.timedelta(
        seconds=KEEP_LOGIN_SECONDS
    ):
        end_session(tok)
        return None
    return SESSIONS.get(tok)


def end_session(tok: str) -> None:
    SESSIONS.pop(tok, None)
    STARTED.pop(tok, None)
    SUDO.pop(tok, None)


def end_sessions(name: str, keep: str = "") -> None:
    """End every login of the account (after its password, name or role changed),
    except the token `keep`: the Admin who changed their own password stays in."""
    for tok in [t for t, s in SESSIONS.items() if s[0] == name and t != keep]:
        end_session(tok)
