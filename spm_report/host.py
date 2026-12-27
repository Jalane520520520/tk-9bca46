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
    os.startfile(path, verb)  # noqa: S606
