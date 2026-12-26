"""账号和密码：程序自带账号，他公司管理员管。

- 密码用 PBKDF2-SHA256 加盐存（Python 自带 hashlib），文件里没有明文。
- 角色：admin（可改密码、加减账号）/ operator（只能出报告）。
- 账号文件 users.json 放在程序目录，内容加密（Windows DPAPI），安装目录外另存副本。

命令行：
    python -m spm_report.auth init            # 没有账号时，建一个管理员，打印初始密码
    python -m spm_report.auth passwd 用户名    # 改密码
"""

from __future__ import annotations

import datetime
import getpass
import hashlib
import hmac
import json
import os
import secrets
import sys
import threading
from pathlib import Path
from typing import Optional

from spm_report import clock, password_rule, secret, state_files
from spm_report.atomic import write_atomic
from spm_report.config import ROOT
from spm_report.console import say

USERS_PATH = ROOT / "users.json"
ITERATIONS = 200_000


def _hash(password: str, salt: bytes, iterations: int = ITERATIONS) -> str:
    return hashlib.pbkdf2_hmac(
        "sha256", password.encode("utf-8"), salt, iterations
    ).hex()


STORE_NAME = "accounts.dat"
_UNKNOWN_NAME_SALT = secrets.token_bytes(16)


def _mirrors(path: Path) -> list:
    if path != USERS_PATH:
        return []
    dirs = [
        os.environ.get(k)
        for k in ("SPM_STATE_DIR", "ProgramData", "LOCALAPPDATA")
    ]
    return [Path(d) / "SPMReport" / STORE_NAME for d in dirs if d]


def _unseal(outer, folder: Path) -> Optional[dict]:
    try:
        data = json.loads(secret.unprotect(outer["sealed"], folder))
        return data if isinstance(data.get("users"), dict) else None
    except (KeyError, TypeError, AttributeError, ValueError, OSError):
        return None  # not sealed by this PC, or not an accounts file


def _open(file: Path) -> Optional[dict]:
    try:
        outer = json.loads(file.read_text("utf-8-sig"))
    except (OSError, ValueError):  # missing, unreadable, or not JSON
        return None
    return _unseal(outer, file.parent)


def load(path: Optional[Path] = None) -> dict:
    path = path or USERS_PATH
    mirrors = _mirrors(path)
    outer = state_files.read_json(
        path, None, dict
    )  # damaged: set aside (ticket 50)
    data = _unseal(outer, path.parent) if outer is not None else None
    if data is None:
        for m in mirrors:
            data = _open(m) if m.exists() else None
            if data is not None:
                return data
    if data is not None:
        return data
    if outer is not None and not any(m.exists() for m in mirrors):
        if isinstance(outer.get("users"), dict):  # the old, unsealed file
            return outer
    return {"users": {}}


def save(data: dict, path: Optional[Path] = None) -> None:
    path = path or USERS_PATH
    text = json.dumps(data, ensure_ascii=False)
    write_atomic(
        path, json.dumps({"sealed": secret.protect(text, path.parent)})
    )
    for m in _mirrors(path):
        try:
            m.parent.mkdir(parents=True, exist_ok=True)
            write_atomic(
                m, json.dumps({"sealed": secret.protect(text, m.parent)})
            )
        except OSError:
            pass


def set_password(
    name: str,
    password: str,
    role: Optional[str] = None,
    path: Optional[Path] = None,
) -> None:
    data = load(path)
    user = data["users"].get(name, {"role": role or "operator"})
    user.update(_hashed(password))
    if role:
        user["role"] = role
    data["users"][name] = user
    save(data, path)


def _hashed(password: str) -> dict:
    """What an account keeps of its password: a new salt and the hash."""
    salt = secrets.token_bytes(16)
    return {
        "salt": salt.hex(),
        "hash": _hash(password, salt),
        "iterations": ITERATIONS,
    }


def verify(
    name: str, password: str, path: Optional[Path] = None
) -> Optional[str]:
    user = load(path)["users"].get(name)
    if not user:
        # Hash anyway, so an unknown name takes as long as a wrong password
        # and the login time does not show which names exist.
        _hash(password, _UNKNOWN_NAME_SALT)
        return None
    got = _hash(
        password,
        bytes.fromhex(user["salt"]),
        user.get("iterations", ITERATIONS),
    )
    return user["role"] if hmac.compare_digest(got, user["hash"]) else None


def rename(old: str, new: str, path: Optional[Path] = None) -> None:
    data = load(path)
    data["users"] = {
        (new if n == old else n): u for n, u in data["users"].items()
    }
    save(data, path)


def delete(name: str, path: Optional[Path] = None) -> None:
    data = load(path)
    data["users"].pop(name, None)
    save(data, path)


INSTALLED_MARK = ".installed"


def _mark(path: Optional[Path]) -> Path:
    return (path or USERS_PATH).with_name(INSTALLED_MARK)


def needs_setup(path: Optional[Path] = None) -> bool:
    p = path or USERS_PATH
    return (
        not load(path)["users"]
        and not _mark(path).exists()
        and not any(m.exists() for m in _mirrors(p))
    )


def setup_admin(password: str, path: Optional[Path] = None) -> bool:
    if not needs_setup(path):
        return False
    password_rule.check(password)
    set_password("admin", password, role="admin", path=path)
    write_atomic(_mark(path), "1")
    return True


def init_admin(path: Optional[Path] = None) -> Optional[str]:
    if load(path)["users"] or _mark(path).exists():
        return None
    password = secrets.token_urlsafe(9)
    while password_rule.missing(
        password
    ):  # a made password follows the rule too
        password = secrets.token_urlsafe(9)
    set_password("admin", password, role="admin", path=path)
    write_atomic(_mark(path), "1")
    return password


CLOCK_SLACK = datetime.timedelta(minutes=10)


def add_trial(
    name: str, password: str, days: int, path: Optional[Path] = None
) -> None:
    set_password(name, password, role="operator", path=path)
    data = load(path)
    data["users"][name]["trial_days"] = int(days)
    data["users"][name].pop("first_login", None)
    save(data, path)


def trial_left(
    user: dict, now: Optional[datetime.datetime] = None
) -> Optional[datetime.timedelta]:
    if not user.get("trial_days"):
        return None
    days = datetime.timedelta(days=user["trial_days"])
    if not user.get("first_login"):
        return days
    return (
        datetime.datetime.fromisoformat(user["first_login"])
        + days
        - (now or clock.now())
    )


def check_access(
    name: str,
    now: Optional[datetime.datetime] = None,
    path: Optional[Path] = None,
    first: bool = False,
    data: Optional[dict] = None,
) -> str:
    """Why the account may not use the app now ("" when it may). `data` is the
    accounts file when the caller has just read it, so it is read once."""
    now = now or clock.now()
    data = data or load(path)
    seen = data.get("last_seen")
    user = data["users"].get(name)
    if not user:
        return "账号不存在"
    if (
        user.get("trial_days")
        and seen
        and now < datetime.datetime.fromisoformat(seen) - CLOCK_SLACK
    ):
        return "系统时间早于上次使用时间，请校正系统时间后重新登录"
    changed = False
    if user.get("trial_days") and not user.get("first_login") and first:
        user["first_login"] = now.isoformat(timespec="seconds")
        changed = True
    left = trial_left(user, now)
    if not seen or now > datetime.datetime.fromisoformat(
        seen
    ) + datetime.timedelta(minutes=1):
        data["last_seen"] = now.isoformat(timespec="seconds")
        changed = True
    if changed:
        save(data, path)
    if left is not None and left <= datetime.timedelta(0):
        return "试用期已结束，请联系供应商开通正式账号"
    return ""


_RESET_LOCK = threading.Lock()  # one reset by certificate at a time


def reset_with_certificate(
    raw: bytes,
    password: str,
    path: Optional[Path] = None,
    machine: Optional[str] = None,
    public_key_b64: Optional[str] = None,
) -> str:
    from spm_report import license as lic

    serial = lic.check_reset(raw, machine, public_key_b64).get("serial")
    password_rule.check(password)
    # "unused?" and "now used" as one step: the same certificate sent twice at once
    # resets once
    with _RESET_LOCK:
        return _reset_once(serial, password, path)


def _reset_once(serial, password: str, path: Optional[Path]) -> str:
    data = load(path)
    if serial in data.get("reset_used", []):
        raise ValueError("该重设证书已使用，请联系供应商重新获取")
    name = next(
        (n for n, u in data["users"].items() if u.get("role") == "admin"), None
    )
    if not name:
        raise ValueError(
            "无法读取管理员账号，请使用安装本软件时的 Windows 用户登录后重试"
        )
    data["users"][name].update(_hashed(password))
    data.setdefault("reset_used", []).append(serial)
    save(
        data, path
    )  # the new password and "used" in one write: a stop leaves neither
    return name


def _new_password(prompt: str) -> str:
    """A new password typed at the command line; stops, saying why, if it is weak."""
    password = getpass.getpass(prompt)
    try:
        password_rule.check(password)
    except password_rule.WeakPassword as e:
        raise SystemExit(str(e)) from None
    return password


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if argv[:1] == ["init"]:
        pw = init_admin()
        say(
            "已有账号，没有新建"
            if pw is None
            else f"已建管理员 admin，初始密码：{pw}（只在这里显示一次）"
        )
    elif argv[:1] == ["passwd"] and len(argv) == 2:
        # login_guard imports this module; the new password must end a wait (issue #97)
        from spm_report import login_guard

        login_guard.set_password(argv[1], _new_password("新密码："))
        say("已改")
    elif argv[:1] == ["trial"] and len(argv) == 3:
        add_trial(argv[1], _new_password("试用账号的密码："), int(argv[2]))
        say(f"已建试用账号 {argv[1]}，{argv[2]} 天，从第一次登录开始算")
    else:
        say(__doc__ or "")


if __name__ == "__main__":
    main()
