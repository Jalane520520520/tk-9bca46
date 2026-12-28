from __future__ import annotations

import os
from pathlib import Path
from typing import NamedTuple

from spm_report import web_state

MAX_LINKS = 500
NO_ACCOUNT = ""


class Made(NamedTuple):
    """One file the app made: where it is and which account made it. Only that account may fetch it."""

    path: Path
    owner: str


class NotMadeByTheApp(PermissionError):
    """A path the app did not make in this run: Windows is never asked to open it."""


def register_made(path: Path, owner: str) -> str:
    """Remember a file the app made for its owner; returns the name its download link carries.

    Two Reports with one file name (two folders) must not share a link, so the second gets
    `name~2.docx`, the third `name~3.docx` and so on."""
    made = web_state.STATE.setdefault("made", {})
    key, k = path.name, 2
    entry = Made(path, owner)
    while made.get(key, entry) != entry:
        key = f"{path.stem}~{k}{path.suffix}"
        k += 1
    made[key] = entry
    while len(made) > MAX_LINKS:
        del made[next(iter(made))]
    return key


def is_made(path: "str | os.PathLike[str]") -> bool:
    wanted = Path(path).resolve()
    return any(
        entry.path.resolve() == wanted
        for entry in web_state.STATE.get("made", {}).values()
    )


def start_made(path: "str | os.PathLike[str]", verb: str = "open") -> None:
    """Hand a file or folder the app made to the Windows shell (`verb` is "open" or "print").

    Raises NotMadeByTheApp for any other path."""
    if not is_made(path):
        raise NotMadeByTheApp(f"not made by the app: {path}")
    os.startfile(path, verb)  # noqa: S606
