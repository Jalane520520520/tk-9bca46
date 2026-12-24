"""Checking a password, with a limit on wrong ones in a row.

After LIMIT wrong passwords in a row the account waits WAIT; during the wait no
password is checked, so the right one is refused too and a guesser learns nothing.
A count belongs to the password it was counted against: once the account has a new
password (set by the Admin or with a reset certificate) the old count and wait are void.
The count is kept in a file beside the accounts file, so restarting the program does
not start it again."""

from __future__ import annotations

import dataclasses
import datetime
import json
import threading
from pathlib import Path
from typing import Dict, Optional

from spm_report import auth, state_files
from spm_report.atomic import write_atomic

LIMIT = 5  # wrong passwords in a row
WAIT = datetime.timedelta(minutes=5)
# Names that are no account are remembered too (a guesser must not learn which names
# exist), but only the newest this many: they must not grow the file without end, and
# they never push out a real account's count.
MAX_UNKNOWN_NAMES = 200
LOCKED_MESSAGE = (
    f"密码错误次数过多，请 {int(WAIT.total_seconds() // 60)} 分钟后再试。"
)
WRONG_MESSAGE = "密码不对"
# Checking, counting and saving happen as one step, so a burst of requests in
# parallel cannot get more than LIMIT tries.
_LOCK = threading.Lock()


class MustWait(Exception):
    """Too many wrong passwords in a row: the account waits."""


class WrongPassword(Exception):
    """Not this account's password (or no such account)."""


@dataclasses.dataclass(frozen=True)
class _Count:
    fails: int = 0  # wrong passwords in a row since the last right one or wait
    at: str = ""  # ISO time of the last wrong one: the newest are kept
    until: Optional[datetime.datetime] = None  # the wait ends then
    # The account's salt when counted: every new password gets a new salt (auth), so a
    # different salt means the count was made against a password the account no longer has.
    salt: str = ""


def _path() -> Path:
    return auth.USERS_PATH.with_name("login_guard.json")


def _read() -> Dict[str, _Count]:
    """The counts in the file; an entry that cannot be read is left out."""
    counts = {}
    for name, raw in state_files.read_json(_path(), {}, dict).items():
        try:
            until = raw.get("until")
            counts[name] = _Count(
                int(raw.get("fails", 0)),
                str(raw.get("at", "")),
                datetime.datetime.fromisoformat(until) if until else None,
                str(raw.get("salt", "")),
            )
        except (AttributeError, TypeError, ValueError):
            continue
    return counts


def _write(counts: Dict[str, _Count]) -> None:
    accounts = auth.load()["users"]
    unknown = sorted(
        (n for n in counts if n not in accounts), key=lambda n: counts[n].at
    )
    dropped = set(unknown[: max(len(unknown) - MAX_UNKNOWN_NAMES, 0)])
    counts = {n: c for n, c in counts.items() if n not in dropped}
    write_atomic(
        _path(),
        json.dumps(
            {
                name: {
                    "fails": c.fails,
                    "at": c.at,
                    "until": c.until.isoformat() if c.until else "",
                    "salt": c.salt,
                }
                for name, c in counts.items()
            },
            ensure_ascii=False,
        ),
    )


def verify(name: str, password: str, now: datetime.datetime) -> str:
    """The account's role when the password is right. Raises MustWait while the account
    waits, else WrongPassword, counting it; the LIMIT-th in a row starts the wait."""
    with _LOCK:
        counts = _read()
        salt = auth.load()["users"].get(name, {}).get("salt", "")
        count = counts.get(name, _Count())
        # counted against a password the account no longer has
        if count.salt != salt:
            count = _Count()
        if count.until and now < count.until:
            raise MustWait(LOCKED_MESSAGE)
        role = auth.verify(name, password)
        if role:
            if counts.pop(name, None):
                _write(counts)
            return role
        fails = count.fails + 1
        counts[name] = (
            _Count(0, now.isoformat(), now + WAIT, salt)
            if fails >= LIMIT
            else _Count(fails, now.isoformat(), salt=salt)
        )
        _write(counts)
        raise WrongPassword(WRONG_MESSAGE)


def forget(name: str) -> None:
    """The account was renamed or deleted: its count must not pass to a new account."""
    with _LOCK:
        counts = _read()
        if counts.pop(name, None):
            _write(counts)
