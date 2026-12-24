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
from collections.abc import Iterable
from pathlib import Path
from typing import NamedTuple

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


def _time(text: str | None) -> datetime.datetime | None:
    found = EVENT_TIME.match((text or "").strip())
    return datetime.datetime.fromisoformat(found.group()) if found else None


def _name(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


KERNEL_GENERAL = "Microsoft-Windows-Kernel-General"  # writes event 1, "the system time changed"
EVENTLOG = (
    "Microsoft-Windows-Eventlog"  # writes event 104, "the log was cleared"
)


def parse_events(xml_text: str) -> ClockLog:
    """What `wevtutil qe System /f:xml` prints: one <Event> per entry, with no single root around them. Other
    providers also write events numbered 1 and 104; only the two above are the ones that mean a clock change or
    a cleared log, so the provider is told apart here, not in the query (quoting a provider name in the query
    failed on a client PC)."""
    log = ClockLog([], [])
    try:
        root = ET.fromstring("<Events>" + xml_text + "</Events>")
    except ET.ParseError:
        return log
    for event in root:
        parts = {_name(e.tag): e for e in event.iter()}
        provider = (
            parts["Provider"].get("Name") if "Provider" in parts else None
        )
        event_id = parts["EventID"].text if "EventID" in parts else None
        if provider == KERNEL_GENERAL and event_id == "1":
            data = {
                e.get("Name"): e.text
                for e in event.iter()
                if _name(e.tag) == "Data"
            }
            old, new = _time(data.get("OldTime")), _time(data.get("NewTime"))
            if old and new:
                log.changes.append(ClockChange(old, new))
        elif (
            provider == EVENTLOG
            and event_id == "104"
            and "TimeCreated" in parts
        ):
            created = _time(parts["TimeCreated"].get("SystemTime"))
            if created:
                log.cleared.append(created)
    return log


def _wevtutil(event_id: int, count: int) -> str:
    """The System log entries with this event id, newest first. Only a plain EventID query: that is the shape
    that ran on the client PC."""
    return subprocess.run(
        [
            "wevtutil",
            "qe",
            "System",
            f"/q:*[System[(EventID={event_id})]]",
            "/f:xml",
            "/rd:true",
            f"/c:{count}",
        ],
        capture_output=True,
        text=True,
        timeout=20,
        creationflags=0x08000000,
        check=False,
    ).stdout


def read_clock_log() -> ClockLog:
    """The seam to the Windows System log. Off Windows, or when it cannot be read, nothing is known."""
    if sys.platform != "win32":
        return ClockLog([], [])
    try:
        return parse_events(_wevtutil(1, LOOK_BACK) + _wevtutil(104, 50))
    except (OSError, subprocess.SubprocessError):
        return ClockLog([], [])


def floor_from_log(log: ClockLog) -> datetime.date | None:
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


def newest_file_date(folders: Iterable[Path]) -> datetime.date | None:
    stamps = [stamp for folder in folders for stamp in _stamps_in(folder)]
    return datetime.date.fromtimestamp(max(stamps)) if stamps else None


def known_floor(limit: datetime.date | None) -> datetime.date | None:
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
