from __future__ import annotations

import json
import math
import re
import threading
import unicodedata
from pathlib import Path
from typing import Dict, Optional

from spm_report import state_files
from spm_report.atomic import write_atomic
from spm_report.config import ROOT, load_report

PATH = ROOT / "ui_settings.json"
_FILE_LOCK = threading.Lock()
LEVELS = ("正常", "预警", "停机")
# 新装好的软件没有报警值，管理员一个个填（Jalane 12-18，ticket 48）
DEFAULT_THRESHOLDS = {
    "HDm": {},
    "HDc": {},
    "速度 RMS": {},
}


def load(path: Optional[Path] = None) -> dict:
    path = path or PATH
    data = {
        "title": load_report().title,
        "thresholds": json.loads(json.dumps(DEFAULT_THRESHOLDS)),
    }
    with _FILE_LOCK:  # a damaged file is set aside as <name>.bad (ticket 50)
        saved = state_files.read_json(path, None, dict)
    if saved is not None:
        if "title" in saved:
            data["title"] = clean_title(str(saved.get("title") or ""))
        if isinstance(saved.get("thresholds"), dict):
            data["thresholds"].update(saved["thresholds"])
        per = saved.get("device_thresholds")
        if isinstance(per, dict):
            data["device_thresholds"] = {
                str(no): clean_thresholds(th)
                for no, th in per.items()
                if isinstance(th, dict)
            }
        by_db = saved.get("db_device_thresholds")
        if isinstance(by_db, dict):
            data["db_device_thresholds"] = {
                str(db): {
                    str(no): clean_thresholds(th)
                    for no, th in m.items()
                    if isinstance(th, dict)
                }
                for db, m in by_db.items()
                if isinstance(m, dict)
            }
    data.setdefault("device_thresholds", {})
    data.setdefault("db_device_thresholds", {})
    return data


REPORT_DB_PATH = ROOT / "report_db.json"


def operators_db_choice() -> str:
    """管理员最后选定的数据库（操作员数据库）；存在 report_db.json 里，重启后还在。没选过就是空串。"""
    got = state_files.read_json(REPORT_DB_PATH, {}, dict).get("db", "")
    return got if isinstance(got, str) else ""


def save_operators_db_choice(db: str) -> None:
    if db and db != operators_db_choice():
        with _FILE_LOCK:
            write_atomic(
                REPORT_DB_PATH, json.dumps({"db": db}, ensure_ascii=False)
            )


def device_map(ui: dict, db: str) -> dict:
    """某个库里各设备的限值。这个库还没存过，就是原来那份（device_thresholds，旧版也读它）；存过之后只认自己的。"""
    return (
        ui["db_device_thresholds"][db]
        if db in ui.get("db_device_thresholds", {})
        else ui.get("device_thresholds", {})
    )


def for_device(ui: dict, no: str, db: str) -> dict:
    return device_map(ui, db).get(no, ui["thresholds"])


def clean_thresholds(th) -> dict:
    from spm_report.measurement_catalog import alarm_items

    out = {}
    for label in (i.label for i in alarm_items()):
        row = th.get(label) if isinstance(th, dict) else None
        out[label] = {}
        for lv in LEVELS:
            v = (
                stored_number(row.get(lv))
                if isinstance(row, dict) and row.get(lv) is not None
                else None
            )
            if v is not None:
                out[label][lv] = v
    return out


def save(data: dict, path: Optional[Path] = None) -> None:
    path = path or PATH
    text = json.dumps(data, ensure_ascii=False, indent=2)
    with _FILE_LOCK:
        write_atomic(path, text)


# What a typed limit may look like. The page's script is built from these two
# patterns (web_quick_js.py), so page and server cannot read a text differently.
# Plain decimal digits only: 0x10, 1e3 and 0b11 are code, not a limit (ticket 11).
LIMIT_SHAPE = r"[+-]?(?:[0-9]+\.?[0-9]*|\.[0-9]+)"
LIMIT_THOUSANDS = r"[+-]?[1-9][0-9]{0,2},[0-9]{3}"


def parse_number(text: str) -> Optional[float]:
    """A typed limit: full-width digits, a decimal comma and the Chinese full stop are
    the number (4,5 is 4.5); 1,000 could be either, so no guess. The page reads it
    with the same two patterns and the same steps (LIMIT_SHAPE, LIMIT_THOUSANDS)."""
    text = (
        unicodedata.normalize("NFKC", text or "").strip().replace("\u2212", "-")
    )
    text = re.sub("[\u3002\uff61]", ".", text)
    if re.fullmatch(LIMIT_THOUSANDS, text):
        return None
    text = re.sub(r"^([^,.]*),([^,.]*)$", r"\1.\2", text)
    if not re.fullmatch(LIMIT_SHAPE, text):
        return None
    v = float(text)
    return v if math.isfinite(v) else None


def stored_number(value) -> Optional[float]:
    """A limit read back from the file: a number is a number (str(1e-05) is code to
    parse_number), text is read as a typed one."""
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return float(value) if math.isfinite(value) else None
    return parse_number(str(value))


def show_number(v: float) -> str:
    """限值写回表格：读回来要是同一个数（:g 只留 6 位，12.345678 存回去就成了 12.3457）。"""
    text = repr(float(v))
    return text[:-2] if text.endswith(".0") else text


def clean_title(text: str) -> str:
    """表头进 Word，控制字符会让生成整个失败（用户 11-01）。"""
    return "".join(c for c in text if ord(c) >= 32 and ord(c) != 127).strip()


def thresholds_from_form(form: Dict[str, list], labels, old=None) -> dict:
    """An empty box removes the limit; text that is no number keeps the old one (P-20)."""
    out = {}
    for label in labels:
        out[label] = {}
        for lv in LEVELS:
            text = form.get(f"th|{label}|{lv}", [""])[0]
            v = parse_number(text)
            if v is None and (text or "").strip():
                v = ((old or {}).get(label) or {}).get(lv)
            if v is not None:
                out[label][lv] = v
    return out
