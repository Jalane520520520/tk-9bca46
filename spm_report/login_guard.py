"""How many wrong passwords an account may have in a row before it must wait.

The count is kept in a file beside the accounts file, so restarting the program does
not start it again. A wrong password while waiting is not checked and does not lengthen
the wait; the right one is refused until the wait ends, so a guesser learns nothing."""

from __future__ import annotations

import datetime
import json
import threading
from pathlib import Path

from spm_report import auth, state_files
from spm_report.atomic import write_atomic

LIMIT = 5  # wrong passwords in a row
WAIT = datetime.timedelta(minutes=5)
KEPT = 200  # accounts remembered at most; made-up names cannot grow the file without end
LOCKED = f"密码错误次数过多，请 {WAIT.seconds // 60} 分钟后再试。"
_LOCK = threading.Lock()


def _path() -> Path:
    return Path(auth.USERS_PATH).with_name("login_guard.json")


def _load() -> dict:
    return state_files.read_json(_path(), {}, dict)


def _save(data: dict) -> None:
    newest = sorted(data.items(), key=lambda kv: kv[1].get("at", ""))[-KEPT:]
    write_atomic(_path(), json.dumps(dict(newest), ensure_ascii=False))


def must_wait(name: str, now: datetime.datetime) -> bool:
    """True while the account waits after too many wrong passwords."""
    until = _load().get(name, {}).get("until", "")
    return bool(until) and now < datetime.datetime.fromisoformat(until)


def failed(name: str, now: datetime.datetime) -> None:
    """One more wrong password; the LIMIT-th in a row starts the wait."""
    with _LOCK:
        data = _load()
        entry = data.get(name, {})
        fails = entry.get("fails", 0) + 1
        entry = {"fails": fails, "at": now.isoformat()}
        if fails >= LIMIT:
            entry = {
                "fails": 0,
                "at": now.isoformat(),
                "until": (now + WAIT).isoformat(),
            }
        data[name] = entry
        _save(data)


def passed(name: str) -> None:
    """The right password: the count starts again."""
    with _LOCK:
        data = _load()
        if data.pop(name, None) is not None:
            _save(data)
