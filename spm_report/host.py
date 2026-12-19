"""Which kind of computer this is: the one place that reads the platform (S-20).

Read at call time, so a test can set sys.platform and see both answers.

Two places keep the literal `sys.platform == "win32"`: desktop.py, because pyright
(pythonPlatform = Windows) narrows the types of fcntl and the Windows-only objects
only on that literal form, and license.py (the licence fixer's file)."""

from __future__ import annotations

import sys


def is_windows() -> bool:
    return sys.platform.startswith("win")


def is_mac() -> bool:
    return sys.platform == "darwin"
