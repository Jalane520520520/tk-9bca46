"""The Report page plan: for each Machine, the table rows, the Alarm-value lines and how the
rows fall on pages. Word, PDF, the preview and the page estimate all draw this one plan."""

from __future__ import annotations

import dataclasses
import datetime
from decimal import ROUND_HALF_UP, Decimal
from typing import (
    Callable,
    Dict,
    Iterable,
    List,
    NamedTuple,
    Optional,
    Sequence,
    Tuple,
    Union,
)

from spm_report.config import ReportConfig
from spm_report.measurement_catalog import alarm_items
from spm_report.model import Machine, Reading
from spm_report.render_layout import (
    PageOne,
    PageShape,
    is_dense,
    page_one,
    paginate_device,
    row_heights,
)

NO_DATA = "..."
ABNORMAL = "..."
COLS = ["测点", "测点名称", "测量技术", "单位", "测量值", "测量时间"]
NO_RESULTS_ROW = ["（这台设备没有测量结果）", "", "", "", "", ""]
WARN = "\u26a0"
ALARM_TITLE, ALARM_WORD = "报警统计", "故障"


def over_limit(label: str, value: Optional[float], thresholds) -> bool:
    th = (thresholds or {}).get(label) or {}
    limits = [th[k] for k in ("预警", "停机") if th.get(k) is not None]
    return value is not None and bool(limits) and value >= min(limits)


def fmt2(v: Optional[float], decimals: int = 2) -> str:
    if v is None:
        return "—"
    q = Decimal(1).scaleb(-decimals)
    got = Decimal(repr(v)).quantize(q, rounding=ROUND_HALF_UP)
    return str(abs(got) if got == 0 else got)


def fmt_time(t) -> str:
    return "—" if t is None else t.strftime("%Y-%m-%d %H:%M")


def _value_text(r, decimals, over_limit_at) -> Tuple[str, bool]:
    """What a row shows in the value column, and whether it is over a limit."""
    if r is None:
        return NO_DATA, False
    if r.value is None:
        return ABNORMAL, False
    value = fmt2(r.value, decimals)
    # Compare the two-decimal value (0.0299 prints 0.03 and alarms at 0.03), also
    # in 整数 mode: the whole number would miss 4.4 over 4.2 and invent 4.5 over 4.6 (P-12).
    if over_limit_at(float(fmt2(r.value, 2))):
        return value + " " + WARN, True
    return value, False


def table_rows(  # noqa: PLR0913
    readings: Iterable[Reading],
    items: Sequence[str],
    decimals: int = 2,
    shows_every_reading: bool = False,
    thresholds=None,
) -> List[List[str]]:
    names: Dict[str, str] = {}
    by_point: Dict[str, Dict[str, List[Reading]]] = {}
    units = {i.label: i.unit for i in alarm_items()}
    for r in readings:
        names.setdefault(r.point_no, r.point_name)
        slot = by_point.setdefault(r.point_no, {})
        label = r.technique or r.outside
        if label:
            units[label] = r.unit
            found = slot.setdefault(label, [])
            if r.technique:
                found.append(r)
    rows = []
    alarms: List[Tuple[str, str, str, str]] = []
    listed: set = set()  # (point, label) pairs already in the alarm summary
    for point in sorted(by_point):  # noqa: PLR1702
        first = True
        for label in [
            i for i in dict.fromkeys(items) if i in by_point[point]
        ] or [""]:
            unit = units.get(label, "")
            found = sorted(
                by_point[point].get(label, []),
                key=lambda r: r.measured_at or datetime.datetime.min,
                reverse=True,
            )
            setups = list(dict.fromkeys(r.setup for r in found))
            groups = (
                [[r for r in found if r.setup == s] for s in setups]
                if len(setups) > 1
                else [found]
            )
            for r in [
                r for g in groups for r in (g if shows_every_reading else g[:1])
            ] or [None]:
                shown_label = (
                    f"{label}（{r.setup}）"
                    if r and r.setup and len(setups) > 1
                    else label
                )
                value, over = _value_text(
                    r,
                    decimals,
                    lambda v, label=label: over_limit(label, v, thresholds),
                )
                rows.append(
                    [
                        point if first else "",
                        names[point] if first else "",
                        shown_label,
                        unit,
                        value,
                        fmt_time(r.measured_at if r else None),
                    ]
                )
                first = False
                if over and (point, shown_label) not in listed:
                    listed.add((point, shown_label))
                    alarms.append((point, shown_label, unit, value))
    if alarms:
        rows.append([""] * len(COLS))
        rows.append([ALARM_TITLE, f"共 {len(alarms)} 项", "", "", "", ""])
        rows += [
            [point, names[point], label, unit, value, ALARM_WORD]
            for point, label, unit, value in alarms
        ]
    return rows


class AlarmValues:
    """The Alarm values a Report prints with: one set for every Machine (glob), and the
    Machines that have their own (per, by Machine number)."""

    def __init__(self, glob, per):
        self.glob, self.per = glob, per

    def __call__(self, no):
        return self.per.get(no, self.glob)


# One set of Alarm values for every Machine, or a callable giving each Machine its own.
AlarmValuesArg = Union[
    Dict[str, Dict[str, float]],
    Callable[[str], Dict[str, Dict[str, float]]],
    None,
]


def th_of(thresholds, no: str):
    return thresholds(no) if callable(thresholds) else thresholds


def limit_lines(
    thresholds: Dict[str, Dict[str, float]], decimals: Optional[int] = None
) -> List[str]:
    lines = []
    for item in alarm_items():
        th = thresholds.get(item.label) or {}
        parts = [
            f"{lv} {th[lv]:g}"
            if decimals is None
            else f"{lv} {fmt2(th[lv], 2)}"  # limits: two decimals in every mode (Jalane 12-18)
            for lv in ("正常", "预警", "停机")
            if th.get(lv) is not None
        ]
        if parts:
            lines.append(f"{item.label}（{item.unit}）：" + "　".join(parts))
    return lines


class Selection(NamedTuple):
    """What a Report is made of: the Machines with their Readings, and how to print them."""

    machines: List[Tuple[Machine, List[Reading]]]
    items: Sequence[str]
    decimals: int
    shows_every_reading: bool
    alarm_values: AlarmValuesArg


@dataclasses.dataclass(frozen=True)
class MachinePlan:
    """One Machine's page group."""

    machine: Machine
    rows: List[List[str]]  # the table; empty when the Machine has no Readings
    alarm_lines: List[str]  # the Alarm-value lines in the picture box
    heights: List[float]  # each table row's height in cm
    rows_per_page: List[int]
    has_lone_end_page: (
        bool  # the signatures need a page of their own (last Machine)
    )

    @property
    def shown(self) -> List[List[str]]:
        """The rows as drawn: a Machine without Readings shows one line saying so."""
        return self.rows or [NO_RESULTS_ROW]

    @property
    def is_dense(self) -> bool:
        return is_dense(len(self.rows))

    @property
    def page_count(self) -> int:
        return len(self.rows_per_page) + (1 if self.has_lone_end_page else 0)

    def first_page(self, title: str) -> PageOne:
        """Where the title, the info lines, the Point picture box and the table head go
        on this Machine's first page (the PDF and the preview draw from it)."""
        return page_one(
            title, self.machine, PageShape(len(self.alarm_lines), self.is_dense)
        )


def plan_report(sel: Selection, cfg: ReportConfig) -> List[MachinePlan]:
    out = []
    for i, (machine, readings) in enumerate(sel.machines):
        own = th_of(sel.alarm_values, machine.no)
        lines = (
            limit_lines(own, sel.decimals) if own is not None else cfg.limits
        )
        rows = table_rows(
            readings, sel.items, sel.decimals, sel.shows_every_reading, own
        )
        heights = row_heights(rows)
        per_page, lone_end = paginate_device(
            len(rows),
            len(lines),
            last=i == len(sel.machines) - 1,
            heights=heights,
        )
        out.append(
            MachinePlan(machine, rows, lines, heights, per_page, lone_end)
        )
    return out
