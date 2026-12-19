from __future__ import annotations

import datetime
import json
import re
from pathlib import Path
from typing import Dict, List, Optional

from spm_report import state_files
from spm_report.atomic import write_atomic
from spm_report.config import ROOT

PATH = ROOT / "quick_reports.json"
LAST_PATH = ROOT / "last_selection.json"
MAX_CARDS = 30
NCOL = 10
KEYS = (
    "db",
    "machine",
    "item",
    "period",
    "date_from",
    "date_to",
    "with_time",
    "time_from",
    "time_to",
    "fmt",
    "outdir",
    "printer",
)


def _read(path: Path, default):
    """A damaged file is set aside as <name>.bad and the default used (ticket 50)."""
    return state_files.read_json(path, default, type(default))


def _write(path: Path, data) -> None:
    write_atomic(path, json.dumps(data, ensure_ascii=False, indent=1))


def _s(v, n=60) -> str:
    return "".join(c for c in str(v or "") if ord(c) >= 32)[:n]


def clean_card(c) -> Optional[dict]:
    if not isinstance(c, dict):
        return None
    m = [_s(x) for x in (c.get("m") or []) if _s(x)][:500]
    if not m:
        return None
    out = {
        "name": _s(c.get("name"), 80).strip() or "常用报告",
        "db": _s(c.get("db"), 128),
        "m": m,
        "items": [_s(x, 30) for x in (c.get("items") or []) if _s(x, 30)][:20],
        "period": "range" if c.get("period") == "range" else "latest",
    }
    try:
        out["color"] = int(c.get("color", 0)) % NCOL
    except (TypeError, ValueError):
        out["color"] = 0
    if str(c.get("decimals")) in ("0", "2"):
        out["decimals"] = str(c["decimals"])
    if out["period"] == "range":
        out["from"], out["to"] = _s(c.get("from"), 10), _s(c.get("to"), 10)
        if c.get("with_time"):
            out["with_time"] = True
            out["time_from"], out["time_to"] = (
                _s(c.get("time_from"), 5),
                _s(c.get("time_to"), 5),
            )
    return out


def load(path: Optional[Path] = None) -> List[dict]:
    data = _read(path or PATH, [])
    return (
        [c for c in (clean_card(x) for x in data) if c]
        if isinstance(data, list)
        else []
    )


def save(cards, path: Optional[Path] = None) -> List[dict]:
    good = [c for c in (clean_card(x) for x in (cards or [])) if c][:MAX_CARDS]
    _write(path or PATH, good)
    return good


def parse_day(text):
    t = (text or "").strip()
    if not t:
        return None
    parts = (
        [t[:4], t[4:6], t[6:]]
        if re.fullmatch(r"\d{8}", t)
        else re.split(r"[/\-.]", t)
    )
    try:
        return (
            datetime.date(*map(int, parts))
            if len(parts) == 3 and all(x.isdigit() for x in parts)
            else None
        )
    except ValueError:
        return None


def card_form(
    card: dict, today: Optional[datetime.date] = None
) -> Dict[str, list]:
    f = {
        "db": [card.get("db", "")],
        "machine": list(card["m"]),
        "item": list(card.get("items") or []),
        "period": [card.get("period", "latest")],
    }
    if card.get("decimals"):
        f["decimals"] = [card["decimals"]]
    if card.get("period") == "range":
        today = today or datetime.date.today()  # noqa: TID251
        raw = [card.get("from", ""), card.get("to", "")]
        a, b = map(parse_day, raw)
        if any(text.strip() and day is None for text, day in zip(raw, (a, b))):
            f["date_from"], f["date_to"] = (
                [raw[0]],
                [raw[1]],
            )  # 认不出的日期原样交出去，由 selection() 报「格式无效」
        else:
            days = max((b - a).days, 0) if a and b else 0
            f["date_from"] = [
                (today - datetime.timedelta(days=days)).isoformat()
            ]
            f["date_to"] = [today.isoformat()]
        if card.get("with_time"):
            f["with_time"] = ["1"]
            f["time_from"], f["time_to"] = (
                [card.get("time_from", "")],
                [card.get("time_to", "")],
            )
    return f


def remember(
    user: str, form: Dict[str, list], path: Optional[Path] = None
) -> None:
    path = path or LAST_PATH
    data = _read(path, {})
    if not isinstance(data, dict):
        data = {}
    keep = {
        k: [_s(x, 128) for x in form.get(k, [])][:500]
        for k in KEYS
        if form.get(k)
    }
    if data.get(user) == keep:
        return
    data[user] = keep
    try:
        _write(path, data)
    except OSError:
        pass


def last(user: str, path: Optional[Path] = None) -> Dict[str, list]:
    data = _read(path or LAST_PATH, {})
    got = data.get(user) if isinstance(data, dict) else None
    return (
        {
            k: [str(x) for x in v]
            for k, v in got.items()
            if k in KEYS and isinstance(v, list)
        }
        if isinstance(got, dict)
        else {}
    )
