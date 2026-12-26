from __future__ import annotations

import dataclasses
import datetime
import json
from pathlib import Path
from typing import Dict, List, Optional

from spm_report import state_files
from spm_report.atomic import write_atomic
from spm_report.config import ROOT
from spm_report.report_request import (
    PERIOD_LATEST,
    PERIOD_RANGE,
    RawPeriod,
    ReportFile,
    ReportRequest,
)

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
        "period": PERIOD_RANGE
        if c.get("period") == PERIOD_RANGE
        else PERIOD_LATEST,
    }
    try:
        out["color"] = int(c.get("color", 0)) % NCOL
    except (TypeError, ValueError):
        out["color"] = 0
    if str(c.get("decimals")) in ("0", "2"):
        out["decimals"] = str(c["decimals"])
    if out["period"] == PERIOD_RANGE:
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


def card_request(
    card: dict, today: Optional[datetime.date] = None
) -> ReportRequest:
    """What printing the card asks for. A period of two days keeps its length and
    ends today (a standing report wants the newest stretch); a blank or one-sided
    period prints as saved, the same as the page does for those boxes; days that
    cannot be read, or run backwards, are the problem the page words."""
    raw = RawPeriod(
        name=card.get("period", PERIOD_LATEST),
        date_from=card.get("from", ""),
        date_to=card.get("to", ""),
        with_time=bool(card.get("with_time")),
        time_from=card.get("time_from", ""),
        time_to=card.get("time_to", ""),
    )
    period, problem = raw.read()
    if period.d_from and period.d_to:
        today = today or datetime.date.today()  # noqa: TID251
        period = dataclasses.replace(
            period, d_from=today - (period.d_to - period.d_from), d_to=today
        )
    return ReportRequest(
        db=card.get("db", ""),
        machines=tuple(card["m"]),
        items=tuple(card.get("items") or []),
        period=period,
        decimals=0 if card.get("decimals") == "0" else 2,
        period_problem=problem,
        file=ReportFile(is_pdf=True),
    )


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
