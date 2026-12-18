from __future__ import annotations

from datetime import datetime
from typing import Dict, List, Tuple

from spm_report.config import ReportConfig
from spm_report.model import Reading


def latest_only(readings: List[Reading]) -> List[Reading]:
    best: Dict[Tuple[str, str], Reading] = {}
    order: List[Tuple[str, str]] = []
    for r in readings:
        key = (r.point_no, r.technique)
        if key not in best:
            order.append(key)
            best[key] = r
        elif (r.measured_at or datetime.min) > (
            best[key].measured_at or datetime.min
        ):
            best[key] = r
    return [best[k] for k in order]


def table_rows(readings: List[Reading], cfg: ReportConfig) -> List[Reading]:
    rows = latest_only(readings)
    if not cfg.techniques:
        return sorted(rows, key=lambda r: r.point_no)
    rank = {name: i for i, name in enumerate(cfg.techniques)}
    picked = sorted(
        (r for r in rows if r.technique in rank),
        key=lambda r: (r.point_no, rank[r.technique]),
    )
    out = []
    for r in picked:
        label, unit = cfg.techniques[r.technique]
        out.append(
            Reading(
                r.point_no,
                r.point_name,
                label,
                r.value,
                unit or r.unit,
                r.measured_at,
            )
        )
    return out


def fmt_value(v) -> str:
    if v is None:
        return "—"
    if float(v).is_integer():
        return str(int(v))
    return f"{v:.2f}"


def fmt_time(t) -> str:
    if t is None:
        return "—"
    if isinstance(t, datetime):
        return t.strftime("%Y-%m-%d %H:%M:%S")
    return str(t)
