"""Reading a day a person typed. The page's script is built from the same two
patterns (web_quick_js.py), so page and server cannot read a day differently."""

from __future__ import annotations

import datetime
import re
from typing import Optional

# yyyymmdd, or yyyy and a month and a day split by / - or .
DAY_COMPACT = r"([0-9]{4})([0-9]{2})([0-9]{2})"
DAY_SPLIT = r"([0-9]{4})[/.-]([0-9]{1,2})[/.-]([0-9]{1,2})"


def parse_clock(text) -> Optional[datetime.time]:
    m = re.fullmatch(r"(\d{1,2}):?(\d{2})", (text or "").strip())
    if not m or int(m.group(1)) > 23 or int(m.group(2)) > 59:
        return None
    return datetime.time(int(m.group(1)), int(m.group(2)))


def parse_day(text) -> Optional[datetime.date]:
    t = (text or "").strip()
    m = re.fullmatch(DAY_COMPACT, t) or re.fullmatch(DAY_SPLIT, t)
    try:
        return datetime.date(*map(int, m.groups())) if m else None
    except ValueError:
        return None
