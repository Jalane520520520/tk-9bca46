"""Reading the report form: days, periods, thresholds and the selection."""

from __future__ import annotations

import dataclasses
import json
from typing import Optional

from spm_report import (
    config,
    render_layout,
    ui_settings,
    web_state,
)
from spm_report.dates import parse_day
from spm_report.measurement_catalog import alarm_items, tickable_items
from spm_report.page_plan import Selection, plan_report
from spm_report.report_request import (
    Period,
    RawPeriod,
    ReportFile,
    ReportRequest,
)
from spm_report.web_dbchoice import (
    stored_readings,
)


def show_day(text):
    d = parse_day(text)
    return d.strftime("%Y/%m/%d") if d else (text or "")


def in_period(readings, period: Period):
    lo, hi = period.limits()
    out = []
    for r in readings:
        if r.measured_at is None:
            out.append(r)
            continue
        at = r.measured_at.replace(tzinfo=None)
        if (lo and at < lo) or (hi and at > hi):
            out.append(
                dataclasses.replace(
                    r,
                    technique="",
                    value=None,
                    measured_at=None,
                    outside=r.technique,
                )
            )
            continue
        out.append(r)
    return out


def read_request(f) -> ReportRequest:
    """The form of the page, read once."""
    period, problem = RawPeriod(
        name=f.get("period", [""])[0],
        date_from=f.get("date_from", [""])[0],
        date_to=f.get("date_to", [""])[0],
        with_time=bool(f.get("with_time", [""])[0]),
        time_from=f.get("time_from", [""])[0],
        time_to=f.get("time_to", [""])[0],
    ).read()
    db = f.get("db", [""])[0]
    admin = (
        "title" in f
    )  # only the Admin's page sends a title (operator_form drops it)
    return ReportRequest(
        db=db,
        machines=tuple(f.get("machine", [])),
        items=tuple(f.get("item", [])),
        period=period,
        decimals=form_decimals(f),
        db_problem=f.get("db_problem", [""])[0],
        period_problem=problem,
        file=ReportFile(
            pdf=f.get("fmt", [""])[0] == "pdf",
            folder=f.get("outdir", [""])[0],
            name=f.get("fname", [""])[0],
        ),
        title=ui_settings.clean_title(f["title"][0]) if admin else None,
        alarm_values=form_thresholds(f, db) if admin or "th_all" in f else None,
        saves_settings=admin,
    )


def report_title(request: ReportRequest) -> str:
    """The title a Report is printed with: the one typed this time, else the saved one."""
    return (
        request.title
        if request.title is not None
        else ui_settings.load()["title"]
    )


def alarm_values(request: ReportRequest) -> "Thresholds":
    """The Alarm values a Report is printed with: the ones typed this time, else the saved
    ones for its Database."""
    return request.alarm_values or form_thresholds({}, request.db)


PERIOD_EVERY, PERIOD_NEWEST = "时间段内每一次", "只一条最新值"


def period_label(request: ReportRequest) -> str:
    """What the period boxes mean, in the page's words: every reading in the days,
    or only the newest one. Nothing while the days cannot be read."""
    if request.period_problem:
        return ""
    return PERIOD_EVERY if request.period.shows_every_reading else PERIOD_NEWEST


def selection(f, request: Optional[ReportRequest] = None):
    """The devices and readings the form (or an already read request) asks for,
    or None and what is wrong."""
    return select(request or read_request(f))


def select(request: ReportRequest):
    """The Machines and Readings a request asks for, or None and what is wrong."""
    src = web_state.STATE["source"]
    db = request.db
    if db not in src.list_databases():
        return None, request.db_problem or (
            f"数据库「{db}」不存在，请重新选择数据库"
            if db
            else "请先选择数据库"
        )
    if not request.machines or not request.items:
        return None, "请至少选择一台设备和一个测量值"
    available = dict(tickable_items(src, db))
    unsupported = [label for label in request.items if label not in available]
    if unsupported:
        return None, "以下测量值无数据：" + "、".join(
            unsupported
        ) + "，请重新选择"
    if request.period_problem:
        return None, request.period_problem
    ms = [
        dataclasses.replace(m, db=db)
        for m in src.list_machines(db)
        if m.no in request.machines
    ]
    missing = [no for no in request.machines if no not in {m.no for m in ms}]
    if missing:
        return None, f"设备 {'、'.join(missing)} 不在「{db}」里，请刷新页面"
    lo, hi = request.period.limits()
    devices = [
        (m, in_period(stored_readings(src, db, m, lo, hi), request.period))
        for m in ms
    ]
    return Selection(
        devices,
        list(request.items),
        request.decimals,
        request.period.shows_every_reading,
        alarm_values(request),
    ), ""


def form_decimals(f, chosen=None) -> int:
    """位数：给了就用；表单带了就用（0 是整数，其余两位小数）；都没有是两位小数。"""
    if chosen is not None:
        return chosen
    return 0 if (f or {}).get("decimals", ["2"])[0] == "0" else 2


class Thresholds:
    def __init__(self, glob, per):
        self.glob, self.per = glob, per

    def __call__(self, no):
        return self.per.get(no, self.glob)


def form_thresholds(f, db: Optional[str] = None) -> Thresholds:
    ui = ui_settings.load()
    glob, per = (
        ui["thresholds"],
        dict(
            ui_settings.device_map(
                ui, f.get("db", [""])[0] if db is None else db
            )
        ),
    )
    if "th_all" in f:
        try:
            got = json.loads(f.get("th_all", ["{}"])[0] or "{}")
        except ValueError:
            got = None
        if isinstance(got, dict):
            glob = ui_settings.clean_thresholds(got.get("", glob))
            per = {
                str(no)[:128]: ui_settings.clean_thresholds(v)
                for no, v in got.items()
                if no and isinstance(v, dict)
            }
    elif "title" in f:
        glob = ui_settings.thresholds_from_form(
            f, [i.label for i in alarm_items()], glob
        )
    return Thresholds(glob, per)


def page_counts(sel: Selection):
    """(machine number, pages) for each machine of a selection."""
    return [
        (plan.machine.no, plan.page_count)
        for plan in plan_report(sel, config.load_report())
    ]


def estimate_text(f):
    sel, problem = selection(f)
    if sel is None:
        return {"text": "预计页数：" + problem, "warn": False, "total": 0}
    per = page_counts(sel)
    total = sum(n for _, n in per)
    detail = "，".join(f"{no} {n} 页" for no, n in per) if len(per) > 1 else ""
    text = f"预计 {total} 页" + (f"（{detail}）" if detail else "")
    warn = total > render_layout.PAGE_WARN
    if warn:
        text += f"。超过 {render_layout.PAGE_WARN} 页，打印前请确认"
    return {"text": text, "warn": warn, "total": total}


# Windows Chrome 只有 image/* 使用内置「图片文件」标签；列具体 MIME 仍叫「自定义文件」（11-07 真机）。
ACCEPT = "image/*"


def save_admin_settings(f) -> dict:
    ui = ui_settings.load()
    th = form_thresholds(f)
    ui["title"] = ui_settings.clean_title(f.get("title", [""])[0])
    ui["thresholds"] = th.glob
    shown = f.get("selection_db", f.get("db", [""]))[
        0
    ]  # 换库时表里还是上一个库的限值，存回那个库
    ui["db_device_thresholds"][shown] = (
        th.per
    )  # device_thresholds 不动：旧版还读它
    ui_settings.save(ui)
    return ui
