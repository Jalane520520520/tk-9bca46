"""Reading the report form: days, periods, thresholds and the selection."""

from __future__ import annotations

import dataclasses
import datetime
import json
import re

from spm_report import (
    config,
    render_layout,
    render_report,
    ui_settings,
    web_state,
)
from spm_report.quick import parse_day
from spm_report.render_report import (
    ITEMS,
    ReportOptions,
)
from spm_report.web_dbchoice import (
    measurement_items,
    stored_readings,
)


def show_day(text):
    d = parse_day(text)
    return d.strftime("%Y/%m/%d") if d else (text or "")


def parse_clock(text):
    m = re.fullmatch(r"(\d{1,2}):?(\d{2})", (text or "").strip())
    if not m or int(m.group(1)) > 23 or int(m.group(2)) > 59:
        return None
    return datetime.time(int(m.group(1)), int(m.group(2)))


def period_limits(d_from, d_to, t_from=None, t_to=None):
    lo = (
        datetime.datetime.combine(d_from, t_from or datetime.time.min)
        if d_from
        else None
    )
    hi = (
        datetime.datetime.combine(
            d_to,
            t_to.replace(second=59, microsecond=999999)
            if t_to
            else datetime.time.max,
        )
        if d_to
        else None
    )
    return lo, hi


def in_period(readings, d_from, d_to, t_from=None, t_to=None):
    lo, hi = period_limits(d_from, d_to, t_from, t_to)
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


def selection(f):
    src = web_state.STATE["source"]
    db = f.get("db", [""])[0]
    dbs = src.list_databases()
    if db not in dbs:
        return None, f.get("db_problem", [""])[0] or (
            f"数据库「{db}」不存在，请重新选择数据库"
            if db
            else "请先选择数据库"
        )
    chosen = f.get("machine", [])
    items = f.get("item", [])
    if not chosen or not items:
        return None, "请至少选择一台设备和一个测量值"
    available = dict(measurement_items(src, db))
    unsupported = [label for label in items if label not in available]
    if unsupported:
        return None, "以下测量值无数据：" + "、".join(
            unsupported
        ) + "，请重新选择"
    d_from, d_to = (
        parse_day(f.get("date_from", [""])[0]),
        parse_day(f.get("date_to", [""])[0]),
    )
    for raw, day in (
        (f.get("date_from", [""])[0], d_from),
        (f.get("date_to", [""])[0], d_to),
    ):
        if raw.strip() and day is None:
            return None, f"日期 {raw} 格式无效，请按 yyyy/mm/dd 输入"
    if f.get("period", [""])[0] == "latest":
        d_from = d_to = None
    t_from = t_to = None
    if f.get("with_time", [""])[0] and (d_from or d_to):
        t_from, t_to = (
            parse_clock(f.get("time_from", [""])[0]),
            parse_clock(f.get("time_to", [""])[0]),
        )
        for raw, t in (
            (f.get("time_from", [""])[0], t_from),
            (f.get("time_to", [""])[0], t_to),
        ):
            if raw.strip() and t is None:
                return (
                    None,
                    f"时间 {raw.strip()} 格式无效，请按 24 小时制输入，如 15:30",
                )
    if d_from and d_to and d_from > d_to:
        return None, "开始日期不能晚于结束日期"
    if d_from and d_to and d_from == d_to and t_from and t_to and t_from > t_to:
        return None, "开始时间不能晚于结束时间"
    ms = [
        dataclasses.replace(m, db=db)
        for m in src.list_machines(db)
        if m.no in chosen
    ]
    missing = [no for no in chosen if no not in {m.no for m in ms}]
    if missing:
        return None, f"设备 {'、'.join(missing)} 不在「{db}」里，请刷新页面"
    period = d_from, d_to, t_from, t_to
    devices = [
        (
            m,
            in_period(
                stored_readings(src, db, m, *period_limits(*period)), *period
            ),
        )
        for m in ms
    ]
    decimals, every = form_decimals(f), bool(d_from or d_to)
    thresholds = form_thresholds(f)
    return ReportRequest(devices, items, decimals, every, thresholds), ""


@dataclasses.dataclass(frozen=True)
class ReportRequest:
    """What the form asked for, built once by selection() (S-23)."""

    devices: list
    items: list
    decimals: int
    every: bool
    thresholds: Thresholds

    def page_counts(self):
        """(machine number, pages) for each device, as the renderer will set it."""
        return render_report.estimate_report_pages(
            self.devices,
            config.load_report(),
            options=ReportOptions(
                items=self.items,
                decimals=self.decimals,
                thresholds=self.thresholds,
                every=self.every,
            ),
        )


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


def form_thresholds(f) -> Thresholds:
    ui = ui_settings.load()
    glob, per = (
        ui["thresholds"],
        dict(ui_settings.device_map(ui, f.get("db", [""])[0])),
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
            f, [lb for lb, _ in ITEMS], glob
        )
    return Thresholds(glob, per)


def estimate_text(f):
    request, problem = selection(f)
    if request is None:
        return {"text": "预计页数：" + problem, "warn": False, "total": 0}
    per = request.page_counts()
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
