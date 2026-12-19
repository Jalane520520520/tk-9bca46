"""The parts of the computer a test must not share with the next test or with the person's own app.

On Windows the app keeps state outside its folder: a copy of the accounts and of the licence's
last-seen date under ProgramData and LOCALAPPDATA, and a third copy of the date in the registry
(HKCU\\Software\\SPMReport). A test that saved a password or checked a licence left those copies on the
machine: the next test (or the next run) found accounts and a date it never made, and on a person's own
computer the test overwrote the real ones. Every test therefore gets its own folders and its own registry
key, the way a freshly installed machine has them.
"""

from __future__ import annotations

import sys
import types
from pathlib import Path

REG_PATH = r"software\spmreport"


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
        if machine is None:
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
