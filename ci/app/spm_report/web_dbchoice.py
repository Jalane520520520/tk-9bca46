"""Which database the page reads, and the device and item lists of one database."""

from __future__ import annotations

import html
import urllib.parse
from typing import NamedTuple, Optional

from spm_report import config, ui_settings, web_state
from spm_report.render_report import (
    DEFAULT_ITEMS,
)
from spm_report.render_word import (
    find_picture,
)
from spm_report.roles import ADMIN, is_admin
from spm_report.sources import DbError


def stored_readings(src, db, m, lo=None, hi=None):
    get = getattr(src, "readings_in", None)
    return get(db, m, lo, hi) if get else src.readings(db, m)


class OperatorDb(NamedTuple):
    """The Database Operators read (GLOSSARY: Operators' Database)."""

    name: str  # "" when no Database can be shown
    problem: str  # why, in words for the Operator, when name is "" and there is something to say


def operator_db() -> OperatorDb:
    """操作员用哪个库，只在这里定：管理员最后选定的那个（存在 report_db.json，重启后还在）。
    从没选过：库只有一个就用它，有几个就不替他挑（没有库名，有原因）。选定的库已不存在：同样不换别的库。"""
    dbs = web_state.STATE["source"].list_databases()
    chosen = ui_settings.operators_db_choice()
    if not dbs:
        return OperatorDb("", "")  # 没连上数据库：页面已有提示，这里不再加一条
    if chosen in dbs:
        return OperatorDb(chosen, "")
    if chosen:
        return OperatorDb(
            "", f"数据库「{chosen}」不存在，请联系管理员重新选择。"
        )
    if len(dbs) == 1:
        return OperatorDb(dbs[0], "")
    return OperatorDb("", "管理员尚未选择数据库，请联系管理员。")


def admin_page_db(dbs, last: str) -> str:
    """管理员的页面打开在哪个库：先是他选定的（操作员正在用的），没选过就是他上次表单里的，再没有就是第一个。"""
    for db in (ui_settings.operators_db_choice(), last):
        if db in dbs:
            return db
    return dbs[0] if dbs else ""


def choose_operators_db(user, db):
    """管理员在哪个库里做事，就记下哪个库给操作员用。操作员和不存在的库不记。"""
    if (
        is_admin(user)
        and db
        and db in web_state.STATE["source"].list_databases()
    ):
        ui_settings.save_operators_db_choice(db)


def machine_db(src, no: str, database: str = "") -> Optional[str]:
    """设备在哪个库：先问页面上的库，没有再问其余各库；读不了的库跳过。找不到是 None。"""
    # A real machine number may hold / : and the like (P-1/2, P-22): picture files are
    # named by render_word._safe, so only "is it a machine in the database" decides.
    if not no:
        return None
    first = [database] if database else []
    for db in first + [d for d in src.list_databases() if d not in first]:
        if _in_database(src, no, db):
            return db
    return None


def _in_database(src, no: str, database: str) -> bool:
    """Is the machine in that Database; a Database that cannot be read holds none."""
    try:
        return no in {m.no for m in src.list_machines(database)}
    except DbError:
        return False


def _has_machine(src, no: str, database: str = "") -> bool:
    return machine_db(src, no, database) is not None


def picture_of(src, folder, no: str, database: str = ""):
    """设备的测点图：在设备所在的库里找（上传时存在那里）；页面没带库也一样。"""
    found = machine_db(src, no, database)
    return find_picture(folder, no, found) if found is not None else None


def operators_picture(src, folder, no: str, database: str):
    """The machine's picture from the Operators' Database only: a machine that is not
    in it has no picture for them, wherever else it is (ticket 80). picture_of, the
    Admin's, searches every Database."""
    if not _in_database(src, no, database):
        return None
    return find_picture(folder, no, database)


SHOWABLE = (".png", ".jpg", ".jpeg", ".bmp", ".gif")


FALLBACK_TECH = {1: "HDm/HDc", 2: "振动速度", 4: "高清包络值"}


def technique_names(src, db) -> dict:
    get = getattr(src, "techniques", None)
    try:
        names = get(db) if get and db else {}
    except DbError:  # the names are a help, not needed to choose
        names = {}
    return names


def _echoes_group(name: str, tech: str, labels) -> bool:
    n, t = (name or "").strip(), (tech or "").strip()
    if not n:
        return True
    if not t or n == t:
        return True
    if (n.replace(t, "").strip(" 　、,，/·-") or "") in (
        "",
        "值",
        "技术",
        "测量值",
    ):
        return True
    parts = [
        p.strip()
        for p in n.replace("/", "、")
        .replace(",", "、")
        .replace("，", "、")
        .split("、")
        if p.strip()
    ]
    return bool(parts) and all(p in labels for p in parts)


def measurement_catalog(src, db):
    get = getattr(src, "measurement_catalog", None)
    if get:
        return get(db)
    from spm_report.measurement_catalog import build_catalog

    return build_catalog(
        [
            {"assignment": a, "tech_name": name}
            for a, name in technique_names(src, db).items()
        ],
        [],
    )


def measurement_items(src, db):
    result = {}
    for group in measurement_catalog(src, db):
        for value in group["values"]:
            if value["supported"]:
                result.setdefault(value["label"], value["unit"])
    return list(result.items())


def has_data(src, db, m) -> bool:
    return any(r.value is not None for r in stored_readings(src, db, m)) or any(
        r.value is not None for r in src.readings(db, m)
    )


def db_section(src, db, form, role):
    form = form or {}
    chosen_m = set(form.get("machine", [])) if form.get("machine") else None
    chosen_i = (
        set(form.get("item", [])) if form.get("item") else set(DEFAULT_ITEMS)
    )
    pic_dir = config.load_report().picture_dir
    machines = src.list_machines(db) if db else []

    def device_row(m):
        ok = has_data(src, db, m)
        tick = (m.no in chosen_m) if chosen_m is not None else ok
        no = html.escape(m.no)
        pic = find_picture(pic_dir, m.no, db)
        if role != ADMIN:
            thumb = ""
        elif pic and pic.suffix.lower() in SHOWABLE:
            thumb = (
                f"<em class='thumb has' data-no='{no}' title=换测点图 "
                f"style=\"background-image:url('/picture?m={urllib.parse.quote(m.no)}&db={urllib.parse.quote(db or '')}')\"></em>"
            )
        else:
            thumb = f"<em class='thumb{' has' if pic else ''}' data-no='{no}' title={'换测点图' if pic else '选测点图'}>{'图' if pic else '＋'}</em>"
        return (
            f"<label class='ck{'' if ok else ' off'}'><input type=checkbox name=machine value='{no}'"
            f"{' checked' if tick and ok else ''}{'' if ok else ' disabled'}>{no}　{html.escape(m.name)}"
            f"<span data-m='{no}'>{'' if ok else '无数据'}</span>{thumb}</label>"
        )

    groups = {}
    for m in machines:
        groups.setdefault(m.group or "", []).append(m)
    if any(groups):
        mrows = "".join(
            f"<div class=grp><em class=tw></em><input type=checkbox class=gck title=整组勾选>"
            f"<b>{html.escape(g or '未分组')}</b><span class=gn></span></div>"
            f"<div class=gbody>{''.join(device_row(m) for m in ms)}</div>"
            for g, ms in groups.items()
        )
    else:
        empty = (
            "未连接数据库"
            if getattr(src, "not_connected", False)
            else "当前数据库中没有设备"
        )
        mrows = (
            "".join(device_row(m) for m in machines)
            or f"<div class=cap>{empty}</div>"
        )
    irows = ""
    from spm_report.measurement_catalog import display_groups

    for group in display_groups(measurement_catalog(src, db)):
        tech, values = group["name"], group["values"]
        count = f"（{len(values)} 项）" if values else f"（{group['reason']}）"
        setups = "、".join(
            s
            for s in group["setups"]
            if not _echoes_group(s, tech, [v["label"] for v in values])
        )
        setups = (
            f" <small style='color:#86868b'>{html.escape(setups)}</small>"
            if setups
            else ""
        )
        irows += f"<div class=cap><b>{html.escape(tech)}</b> <span>{count}</span>{setups}</div>"
        if not values:
            continue
        boxes = []
        for value in values:
            lb, supported = value["label"], value["supported"]
            why = f"（{value['reason']}）" if not supported else ""
            boxes.append(
                f"<label class='ck{'' if supported else ' off'}'><input type=checkbox name=item value='{html.escape(lb)}'"
                f"{' checked' if supported and lb in chosen_i else ''}{'' if supported else ' disabled'}>"
                f"{html.escape(value.get('short') or lb)}{html.escape(why)}</label>"
            )
        irows += f"<div class=two>{''.join(boxes)}</div>"
        if group["reason"]:
            irows += f"<div class=cap>{html.escape(group['reason'])}</div>"
    if not irows:
        irows = (
            "<div class=cap>"
            + (
                "未连接数据库"
                if getattr(src, "not_connected", False)
                else "当前数据库未配置测量技术"
            )
            + "</div>"
        )
    return mrows, irows
