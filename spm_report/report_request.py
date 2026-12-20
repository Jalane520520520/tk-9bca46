"""What a report is asked for, read once: the form of the page and a quick-report card
both end here, so the period and the problems are worded in one place."""

from __future__ import annotations

import dataclasses
import datetime
from typing import Optional, Tuple

from spm_report.dates import parse_clock, parse_day
from spm_report.page_plan import AlarmValues

PERIOD_RANGE, PERIOD_LATEST = "range", "latest"
PERIODS = (PERIOD_LATEST, PERIOD_RANGE)


@dataclasses.dataclass(frozen=True)
class Period:
    """The days (and clock times) of a report. No day at all is the newest reading."""

    d_from: Optional[datetime.date] = None
    d_to: Optional[datetime.date] = None
    t_from: Optional[datetime.time] = None
    t_to: Optional[datetime.time] = None

    @property
    def shows_every_reading(self) -> bool:
        return bool(self.d_from or self.d_to)

    def limits(self):
        """The first and last moment, or None for an open end."""
        lo = (
            datetime.datetime.combine(
                self.d_from, self.t_from or datetime.time.min
            )
            if self.d_from
            else None
        )
        hi = (
            datetime.datetime.combine(
                self.d_to,
                self.t_to.replace(second=59, microsecond=999999)
                if self.t_to
                else datetime.time.max,
            )
            if self.d_to
            else None
        )
        return lo, hi


@dataclasses.dataclass(frozen=True)
class RawPeriod:
    """The period as typed (or saved): text, not yet read."""

    name: str = PERIOD_LATEST
    date_from: str = ""
    date_to: str = ""
    with_time: bool = False
    time_from: str = ""
    time_to: str = ""

    def read(self) -> Tuple[Period, str]:
        """The period and the first thing wrong with it, in words ('' if fine)."""
        d_from, d_to = parse_day(self.date_from), parse_day(self.date_to)
        for raw, day in ((self.date_from, d_from), (self.date_to, d_to)):
            if raw.strip() and day is None:
                return Period(), f"日期 {raw} 格式无效，请按 yyyy/mm/dd 输入"
        if self.name == PERIOD_LATEST:
            return Period(), ""
        t_from = t_to = None
        if self.with_time and (d_from or d_to):
            t_from = parse_clock(self.time_from)
            t_to = parse_clock(self.time_to)
            for raw, t in ((self.time_from, t_from), (self.time_to, t_to)):
                if raw.strip() and t is None:
                    return (
                        Period(),
                        f"时间 {raw.strip()} 格式无效，请按 24 小时制输入，如 15:30",
                    )
        if d_from and d_to and d_from > d_to:
            return Period(), "开始日期不能晚于结束日期"
        if d_from and d_to and d_from == d_to and t_from and t_to:
            if t_from > t_to:
                return Period(), "开始时间不能晚于结束时间"
        return Period(d_from, d_to, t_from, t_to), ""


@dataclasses.dataclass(frozen=True)
class ReportFile:
    """The file a Report is written to: PDF or Word, the folder typed (blank: the
    Settings' output folder) and the name typed (blank: one made from the time)."""

    is_pdf: bool = False
    folder: str = ""
    name: str = ""


@dataclasses.dataclass(frozen=True)
class ReportRequest:
    """Everything a Report is asked for, read once from the page or a Quick report card:
    which Machines and Items, for which days, in how many decimals, into which file.
    title and alarm_values are what an Admin typed this time (None: the saved ones);
    has_admin_settings says the page sent the Admin's settings to be saved.
    The two problems are what was already wrong when it was read: the database the
    page named, and the period; web_form.select() says them after the choices are checked."""

    db: str
    machines: Tuple[str, ...]
    items: Tuple[str, ...]
    period: Period
    decimals: int = 2
    db_problem: str = ""
    period_problem: str = ""
    file: ReportFile = ReportFile()
    title: Optional[str] = None
    alarm_values: Optional[AlarmValues] = None  # None: the saved ones
    has_admin_settings: bool = False
    settings_db: str = (
        ""  # where the Admin's per-Machine Alarm values are saved
    )
