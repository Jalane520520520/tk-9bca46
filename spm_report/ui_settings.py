from __future__ import annotations

import json
import math
import threading
from pathlib import Path
from typing import Dict, Optional

from spm_report.config import ROOT, load_report

PATH = ROOT / "ui_settings.json"
_FILE_LOCK = threading.Lock()
LEVELS = ("正常", "预警", "停机")
DEFAULT_THRESHOLDS = {"HDm": {}, "HDc": {}, "速度 RMS": {"正常": 2.8, "预警": 4.5, "停机": 7.2}}


def load(path: Optional[Path] = None) -> dict:
    path = path or PATH
    data = {"title": load_report().title, "thresholds": json.loads(json.dumps(DEFAULT_THRESHOLDS))}
    with _FILE_LOCK:
        text = path.read_text(encoding="utf-8") if path.exists() else None
    if text is not None:
        saved = json.loads(text)
        if "title" in saved:
            data["title"] = clean_title(str(saved.get("title") or ""))
        data["thresholds"].update(saved.get("thresholds", {}))
        per = saved.get("device_thresholds")
        if isinstance(per, dict):
            data["device_thresholds"] = {str(no): clean_thresholds(th) for no, th in per.items() if isinstance(th, dict)}
    data.setdefault("device_thresholds", {})
    return data


def for_device(ui: dict, no: str) -> dict:
    return ui.get("device_thresholds", {}).get(no, ui["thresholds"])


def clean_thresholds(th) -> dict:
    from spm_report.render_report import ITEMS
    out = {}
    for label, _ in ITEMS:
        row = th.get(label) if isinstance(th, dict) else None
        out[label] = {}
        for lv in LEVELS:
            v = parse_number(str(row.get(lv, ""))) if isinstance(row, dict) and row.get(lv) is not None else None
            if v is not None:
                out[label][lv] = v
    return out


def save(data: dict, path: Optional[Path] = None) -> None:
    path = path or PATH
    text = json.dumps(data, ensure_ascii=False, indent=2)
    tmp = path.with_suffix(".tmp")
    with _FILE_LOCK:
        tmp.write_text(text, encoding="utf-8")
        tmp.replace(path)


def parse_number(text: str) -> Optional[float]:
    text = (text or "").strip()
    if not text:
        return None
    try:
        v = float(text)
    except ValueError:
        return None
    return v if math.isfinite(v) else None


def clean_title(text: str) -> str:
    """表头进 Word，控制字符会让生成整个失败（用户 11-01）。"""
    return "".join(c for c in text if ord(c) >= 32 and ord(c) != 127).strip()


def thresholds_from_form(form: Dict[str, list], labels) -> dict:
    out = {}
    for label in labels:
        out[label] = {}
        for lv in LEVELS:
            v = parse_number(form.get(f"th|{label}|{lv}", [""])[0])
            if v is not None:
                out[label][lv] = v
    return out
