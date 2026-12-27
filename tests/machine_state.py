from __future__ import annotations

import sys
import types
from pathlib import Path

from spm_report import clock_floor

REG_PATH = r"software\spmreport"
SHELL_FOLDERS = r"user shell folders"  # where Windows keeps the person's Documents and Desktop


class _Key:
    def __init__(self, store: dict):
        self.store = store

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def registry_of_one_test() -> types.SimpleNamespace:
    machine = sys.modules.get("winreg")
    mine: dict = {}
    state = {"made": False}

    def ours(root, sub) -> bool:
        return (
            root == getattr(machine, "HKEY_CURRENT_USER", "HKCU")
            and str(sub).lower().rstrip("\\") == REG_PATH
        )

    def open_key(root, sub, *rest, **named):
        if ours(root, sub):
            if not state["made"]:
                raise FileNotFoundError(2, "no such key")
            return _Key(mine)
        if machine is None or str(sub).lower().endswith(SHELL_FOLDERS):
            raise FileNotFoundError(2, "no such key")
        return machine.OpenKey(root, sub, *rest, **named)

    def create_key(root, sub):
        if ours(root, sub):
            state["made"] = True
            return _Key(mine)
        raise PermissionError(
            "a test does not create registry keys of the machine"
        )

    def set_value(key, name, reserved, kind, value):
        if not isinstance(key, _Key):
            raise PermissionError(
                "a test does not write registry values of the machine"
            )
        mine[name] = (value, kind)

    def query_value(key, name):
        if isinstance(key, _Key):
            if name not in key.store:
                raise FileNotFoundError(2, "no such value")
            return key.store[name]
        assert machine is not None
        return machine.QueryValueEx(key, name)

    constants = (
        {k: v for k, v in vars(machine).items() if k.isupper()}
        if machine
        else {}
    )
    constants.setdefault("HKEY_CURRENT_USER", "HKCU")
    constants.setdefault("REG_SZ", 1)
    return types.SimpleNamespace(
        **constants,
        OpenKey=open_key,
        CreateKey=create_key,
        SetValueEx=set_value,
        QueryValueEx=query_value,
    )


def use_own_state(monkeypatch, folder: Path) -> None:
    for name in ("ProgramData", "LOCALAPPDATA"):
        own = folder / name
        own.mkdir(parents=True, exist_ok=True)
        monkeypatch.setenv(name, str(own))
    monkeypatch.setitem(sys.modules, "winreg", registry_of_one_test())
    monkeypatch.setattr(
        clock_floor, "read_clock_log", lambda: clock_floor.ClockLog([], [])
    )
    monkeypatch.setattr(clock_floor, "watched_folders", lambda: [])
    home = folder / "home"
    # Windows expands the user's AppData from USERPROFILE. Without AppData\Local the shell loses LocalAppData and
    # Edge, started by a browser test inside this env, refuses remote debugging (PR 24 run 50458474507).
    for sub in ("Desktop", "AppData/Local", "AppData/Roaming"):
        (home / sub).mkdir(parents=True, exist_ok=True)
    for name in ("USERPROFILE", "HOME"):
        monkeypatch.setenv(name, str(home))
    monkeypatch.setenv("SPM_LAUNCHER_DIR", str(home / "Desktop"))
