from __future__ import annotations

import datetime


def now() -> datetime.datetime:
    return datetime.datetime.now()


def today() -> datetime.date:
    return datetime.date.today()
