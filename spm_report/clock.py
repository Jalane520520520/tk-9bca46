"""The one place the app reads the clock (R64). Everything else takes the time as a
parameter and, when none is given, asks here; a test passes its own time instead.

pyproject.toml lets this file, and only this file, call the clock functions that
ruff's banned-api rule (TID251) forbids everywhere else."""

from __future__ import annotations

import datetime


def now() -> datetime.datetime:
    return datetime.datetime.now()


def today() -> datetime.date:
    return datetime.date.today()
