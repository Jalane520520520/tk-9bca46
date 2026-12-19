"""The parts of the computer a test must not share with the next test or with the person's own app.

On Windows the app keeps state outside its folder: a copy of the accounts and of the licence's
last-seen date under ProgramData and LOCALAPPDATA, and a third copy of the date in the registry
(HKCU\\Software\\SPMReport). A test that saved a password or checked a licence left those copies on the
machine: the next test (or the next run) found accounts and a date it never made, and on a person's own
computer the test overwrote the real ones. Every test therefore gets its own folders and its own registry
key, the way a freshly installed machine has them. The person's own folders are not a test's either: the
web server deleted the real Desktop 打开报告.url and made Documents\\振动测量报告 when a test started it, so
the home folder, Documents and the Desktop shortcut folder are the test's own as well.
"""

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
    """A winreg whose HKCU\\Software\\SPMReport is kept in memory; every other key is the machine's, read only."""
    machine = sys.modules.get("winreg")
    mine: dict = {}  # value name -> (value, type); absent until the app creates the key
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
            # the person's real Documents and Desktop are not a test's to name: the app falls back to the home folder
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
    """ProgramData, LOCALAPPDATA and the registry key of the licence date are this test's own."""
    for name in ("ProgramData", "LOCALAPPDATA"):
        own = folder / name
        own.mkdir(parents=True, exist_ok=True)
        monkeypatch.setenv(name, str(own))
    monkeypatch.setitem(sys.modules, "winreg", registry_of_one_test())
    # The machine's own clock-change log and file dates are not a test's: a test that wants either says so.
    monkeypatch.setattr(
        clock_floor, "read_clock_log", lambda: clock_floor.ClockLog([], [])
    )
    monkeypatch.setattr(clock_floor, "watched_folders", lambda: [])
    home = (
        folder / "home"
    )  # Path.home(): Documents, the report folder, the Desktop
    # Windows expands the user's AppData from USERPROFILE. Without AppData\Local the shell loses LocalAppData and
    # Edge, started by a browser test inside this env, refuses remote debugging (PR 24 run 50458474507).
    for sub in ("Desktop", "AppData/Local", "AppData/Roaming"):
        (home / sub).mkdir(parents=True, exist_ok=True)
    for name in ("USERPROFILE", "HOME"):
        monkeypatch.setenv(name, str(home))
    monkeypatch.setenv("SPM_LAUNCHER_DIR", str(home / "Desktop"))
