"""Which kind of computer this is: the one place that reads the platform (S-20).

Read at call time, so a test can set sys.platform and see both answers.

Two places keep the literal `sys.platform == "win32"`: desktop.py, because pyright
(pythonPlatform = Windows) narrows the types of fcntl and the Windows-only objects
only on that literal form, and license.py (the licence fixer's file)."""

from __future__ import annotations

import os
import sys


def is_windows() -> bool:
    return sys.platform.startswith("win")


def is_mac() -> bool:
    return sys.platform == "darwin"


def start_in_windows(
    path: "str | os.PathLike[str]", verb: str = "open"
) -> None:
    """Hand a file the app wrote (a Report, a check result) or its output folder to Windows,
    which opens it, or with verb "print" prints it, in the program set for its kind. Windows
    has no other way to do this, so it is the one place the app starts a program by a path;
    every path given here is one the app itself made."""
    os.startfile(path, verb)  # noqa: S606
