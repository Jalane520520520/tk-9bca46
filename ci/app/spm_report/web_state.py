"""What the web layer shares: the open session state, the one clock, constants."""

from __future__ import annotations

import datetime
from typing import Any, Dict

from spm_report import auth

SESSIONS = {}
SUDO = {}
SUDO_SECONDS = 2 * 3600
KEEP_LOGIN_SECONDS = 30 * 24 * 3600
TRIAL_CHOICES = (3, 7)
PREVIEW_MAX_PAGES = 30
STATE: Dict[str, Any] = {"source": None, "settings": None}

FAULT = "程序出错了，这次操作没有完成。请重试；仍然出错，请将本机 desktop.log 交给供应商检查。"


def now() -> datetime.datetime:
    """The web layer's clock. This is the only place it reads the time;
    everything else takes the time as a parameter or asks Handler.clock."""
    return datetime.datetime.now()  # noqa: TID251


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
