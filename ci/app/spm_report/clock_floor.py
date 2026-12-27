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

CLOCK_SYNC_ALLOWANCE = datetime.timedelta(days=1)
CLOCK_CHANGES_READ = 500
LOG_CLEARINGS_READ = 50
CLOCK_CHANGED_EVENT = 1
LOG_CLEARED_EVENT = 104
EVENT_TIME = re.compile(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d")


class ClockChange(NamedTuple):
    old: datetime.datetime
    new: datetime.datetime


class ClockLog(NamedTuple):
    changes: list[ClockChange]
    cleared: list[datetime.datetime]


def _time(text: Optional[str]) -> Optional[datetime.datetime]:
    found = EVENT_TIME.match((text or "").strip())
    return datetime.datetime.fromisoformat(found.group()) if found else None


def _name(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


KERNEL_GENERAL = "Microsoft-Windows-Kernel-General"
EVENTLOG = "Microsoft-Windows-Eventlog"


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
        if provider == KERNEL_GENERAL and event_id == str(CLOCK_CHANGED_EVENT):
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
            and event_id == str(LOG_CLEARED_EVENT)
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
    ).stdout


def read_clock_log() -> ClockLog:
    """The seam to the Windows System log. Off Windows, or when it cannot be read, nothing is known."""
    if sys.platform != "win32":
        return ClockLog([], [])
    try:
        return parse_events(
            _wevtutil(CLOCK_CHANGED_EVENT, CLOCK_CHANGES_READ)
            + _wevtutil(LOG_CLEARED_EVENT, LOG_CLEARINGS_READ)
        )
    except (OSError, subprocess.SubprocessError):
        return ClockLog([], [])


def floor_from_log(log: ClockLog) -> Optional[datetime.date]:
    """The latest date the log proves the clock had reached: where a jump back of more than a day started, or
    when the log was cleared (a cleared log hides older jumps, so the moment of clearing is all it still says)."""
    dates = [
        change.old.date()
        for change in log.changes
        if change.old - change.new > CLOCK_SYNC_ALLOWANCE
    ]
    dates += [when.date() for when in log.cleared]
    return max(dates, default=None)


def watched_folders() -> list[Path]:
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
