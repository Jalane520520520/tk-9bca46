"""Where the app writes what went wrong: desktop.log in the per-folder profile directory."""

from __future__ import annotations

import hashlib
import json
import logging
import os
import secrets
import tempfile
import traceback
from logging.handlers import RotatingFileHandler
from pathlib import Path

from spm_report.config import ROOT


def profile_dir(root=ROOT, base=None):
    if base is None:
        base = Path(
            os.environ.get(
                "LOCALAPPDATA", str(Path.home() / "Library/Application Support")
            )
        )
    identity = hashlib.sha256(str(Path(root).resolve()).encode()).hexdigest()[
        :16
    ]
    return Path(base) / "SPMReport" / ("desktop-" + identity)


STAMPED = "%(asctime)s %(message)s"
# Entries that could be written neither to desktop.log nor to the second place; written at the next chance.
kept_in_memory: list[tuple[str, str]] = []  # (log folder, finished line)


def _second_place(folder) -> Path:
    """Where a line goes when desktop.log cannot be written: the temp folder, one file per log folder."""
    return (
        Path(tempfile.gettempdir())
        / "SPMReport"
        / (Path(folder).name + "-pending.log")
    )


def _write_lines(folder, text: str, fmt: str = "%(message)s") -> bool:
    try:
        folder = Path(folder)
        folder.mkdir(parents=True, exist_ok=True)
        handler = RotatingFileHandler(
            folder / "desktop.log",
            maxBytes=256_000,
            backupCount=2,
            encoding="utf-8",
        )
        handler.setFormatter(logging.Formatter(fmt))
        handler.handle(
            logging.LogRecord(
                "spm.desktop", logging.INFO, "", 0, text, (), None
            )
        )
        handler.close()
        return True
    except OSError:
        return False


def _keep_elsewhere(folder, line: str) -> None:
    place = _second_place(folder)
    try:
        place.parent.mkdir(parents=True, exist_ok=True)
        with place.open("a", encoding="utf-8") as out:
            out.write(line + "\n")
    except OSError:
        kept_in_memory.append((str(folder), line))


def move_kept_lines(folder) -> None:
    """Lines kept elsewhere while desktop.log could not be written go into it now, oldest first, once."""
    place, lines = _second_place(folder), []
    try:
        lines = place.read_text("utf-8").splitlines()
    except OSError:
        pass
    mine = [line for where, line in kept_in_memory if where == str(folder)]
    if (lines or mine) and _write_lines(folder, "\n".join(lines + mine)):
        kept_in_memory[:] = [k for k in kept_in_memory if k[0] != str(folder)]
        try:
            place.unlink(missing_ok=True)
        except OSError:
            pass


def append_log(folder, message, *args):
    """Write one line. If desktop.log cannot be written, keep the line elsewhere; the next write moves it in."""
    text = message % args if args else message
    line = logging.Formatter(STAMPED).format(
        logging.LogRecord("spm.desktop", logging.INFO, "", 0, text, (), None)
    )
    move_kept_lines(folder)
    if not _write_lines(folder, line):
        _keep_elsewhere(folder, line)


def fault_text(error):
    """Traceback lines and the error name. A message can hold what the user typed, so it is kept only for the
    kinds that cannot: disk and file errors (number and reason, not the name) and bad text or JSON (position only)."""
    parts, seen = [], set()
    while error is not None and id(error) not in seen:
        seen.add(id(error))
        if isinstance(error, OSError) and error.errno:
            message = "[Errno %s] %s" % (error.errno, error.strerror)
        elif isinstance(error, (json.JSONDecodeError, UnicodeError)):
            message = str(error)[:300]
        else:
            message = ""
        parts.append(
            "".join(traceback.format_tb(error.__traceback__))
            + type(error).__name__
            + (": " + message if message else "")
        )
        error = error.__cause__ or error.__context__
    return "Traceback (most recent call last):\n" + "\n-- caused by --\n".join(
        reversed(parts)
    )


class DesktopLogHandler(logging.Handler):
    """The app's log records go into desktop.log: the folder a record names (extra={"folder": ...}),
    else the profile folder. A traceback goes through fault_text, so what a user typed stays out."""

    def emit(self, record: logging.LogRecord) -> None:
        text = record.getMessage()
        if record.exc_info and record.exc_info[1] is not None:
            text += "\n" + fault_text(record.exc_info[1])
        append_log(getattr(record, "folder", None) or profile_dir(), "%s", text)


logger = logging.getLogger("spm")
logger.propagate = (
    False  # desktop.log only; the windowed program has no console
)
logger.setLevel(logging.INFO)
if not any(isinstance(h, DesktopLogHandler) for h in logger.handlers):
    logger.addHandler(DesktopLogHandler())


def new_fault_number() -> str:
    """The short number the error page shows; the same number is in the log line."""
    return secrets.token_hex(3).upper()
