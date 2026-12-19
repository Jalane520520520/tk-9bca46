"""The earliest date this PC can really be at, found without trusting its clock.

A PC that is offline cannot ask anyone the time. It can still remember it: Windows keeps a record of every clock
change, and files keep the date they were last written. A clock turned back to get more time on a dated
certificate cannot undo those. `known_floor` gives the latest date any of them proves; the licence refuses when
the PC's clock is earlier (license.py).
"""

from __future__ import annotations

import datetime
import os
import re
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Iterable, NamedTuple, Optional

from spm_report import faultlog
from spm_report.config import ROOT

# A clock put back by up to this much is Windows' time sync, or daylight saving: not a person turning it back.
TOLERANCE = datetime.timedelta(days=1)
LOOK_BACK = 500  # how many entries of the Windows log are read: far more than a PC makes in years
EVENT_TIME = re.compile(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d")


class ClockChange(NamedTuple):
    old: datetime.datetime  # what the clock said before the change (UTC)
    new: datetime.datetime  # what it said after


class ClockLog(NamedTuple):
    changes: list[
        ClockChange
    ]  # Kernel-General event 1, the record of every change of the PC clock
    cleared: list[
        datetime.datetime
    ]  # System event 104: somebody cleared the log (when)


def _time(text: Optional[str]) -> Optional[datetime.datetime]:
    found = EVENT_TIME.match((text or "").strip())
    return datetime.datetime.fromisoformat(found.group()) if found else None


def _name(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def parse_events(xml_text: str) -> ClockLog:
    """What `wevtutil qe System /f:xml` prints: one <Event> per entry, with no single root around them."""
    log = ClockLog([], [])
    try:
        root = ET.fromstring("<Events>" + xml_text + "</Events>")
    except ET.ParseError:
        return log
    for event in root:
        parts = {_name(e.tag): e for e in event.iter()}
        event_id = parts.get("EventID")
        created = _time(
            parts["TimeCreated"].get("SystemTime")
            if "TimeCreated" in parts
            else None
        )
        data = {
            e.get("Name"): e.text
            for e in event.iter()
            if _name(e.tag) == "Data"
        }
        if event_id is not None and event_id.text == "1":
            old, new = _time(data.get("OldTime")), _time(data.get("NewTime"))
            if old and new:
                log.changes.append(ClockChange(old, new))
        elif event_id is not None and event_id.text == "104" and created:
            log.cleared.append(created)
    return log


QUERY = (
    "*[System[(EventID=1 and Provider[@Name='Microsoft-Windows-Kernel-General'])"
    " or (EventID=104 and Provider[@Name='Microsoft-Windows-Eventlog'])]]"
)


def read_clock_log() -> ClockLog:
    """The seam to the Windows System log. Off Windows, or when it cannot be read, nothing is known."""
    if sys.platform != "win32":
        return ClockLog([], [])
    try:
        out = subprocess.run(
            [
                "wevtutil",
                "qe",
                "System",
                f"/q:{QUERY}",
                "/f:xml",
                "/rd:true",
                f"/c:{LOOK_BACK}",
            ],
            capture_output=True,
            text=True,
            timeout=20,
            creationflags=0x08000000,
        ).stdout
    except (OSError, subprocess.SubprocessError):
        return ClockLog([], [])
    return parse_events(out)


def floor_from_log(log: ClockLog) -> Optional[datetime.date]:
    """The latest date the log proves the clock had reached: where a jump back of more than a day started, or
    when the log was cleared (a cleared log hides older jumps, so the moment of clearing is all it still says)."""
    dates = [
        change.old.date()
        for change in log.changes
        if change.old - change.new > TOLERANCE
    ]
    dates += [when.date() for when in log.cleared]
    return max(dates, default=None)


def watched_folders() -> list[Path]:
    """Where files are written all the time: Windows' own logs and the app's own folders (not looked into)."""
    folders = [Path(ROOT), faultlog.profile_dir()]
    windows = os.environ.get("SystemRoot")
    if windows:
        folders += [
            Path(windows) / "System32" / "winevt" / "Logs",
            Path(windows) / "Logs" / "CBS",
            Path(windows) / "Temp",
        ]
    program_data = os.environ.get("ProgramData")
    if program_data:
        folders.append(Path(program_data) / "SPMReport")
    return folders


def _stamps_in(folder: Path) -> list[float]:
    stamps = []
    try:
        names = os.listdir(folder)
    except OSError:
        return stamps
    for name in names:
        try:
            stamps.append((folder / name).stat().st_mtime)
        except OSError:
            continue
    return stamps


def newest_file_date(folders: Iterable[Path]) -> Optional[datetime.date]:
    stamps = [stamp for folder in folders for stamp in _stamps_in(folder)]
    return datetime.date.fromtimestamp(max(stamps)) if stamps else None


def known_floor(limit: Optional[datetime.date]) -> Optional[datetime.date]:
    """The latest date the event log or the files prove. A date past `limit` is not believed: it is a clock that
    was once wrong the other way, and believing it would lock an honest PC out for good."""
    dates = [
        d
        for d in (
            floor_from_log(read_clock_log()),
            newest_file_date(watched_folders()),
        )
        if d is not None and (limit is None or d <= limit)
    ]
    return max(dates, default=None)
