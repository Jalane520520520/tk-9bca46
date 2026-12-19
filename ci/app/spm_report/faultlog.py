"""Where the app writes what went wrong: desktop.log in the per-folder profile directory."""

from __future__ import annotations

import hashlib
import json
import logging
import os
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


def append_log(folder, message, *args):
    try:
        folder = Path(folder)
        folder.mkdir(parents=True, exist_ok=True)
        handler = RotatingFileHandler(
            folder / "desktop.log",
            maxBytes=256_000,
            backupCount=2,
            encoding="utf-8",
        )
        handler.setFormatter(logging.Formatter("%(asctime)s %(message)s"))
        handler.handle(
            logging.LogRecord(
                "spm.desktop", logging.INFO, "", 0, message, args, None
            )
        )
        handler.close()
    except OSError:
        pass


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


def log_fault(folder, route, error):
    """An error nobody planned for; route is 'METHOD /path' without the query string."""
    append_log(folder, "fault %s\n%s", route, fault_text(error))
