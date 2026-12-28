"""Every Item of every Measuring point in a Database: readable, Unsupported or
No-record, with the reason (ticket 35).

audit_items() takes the Database rows already read (techniques per point and
every record, the newest and the older ones) and returns one Verdict per Item.
An Unsupported item names the record (point, technique number, time) and why
it does not decode; an Item is No-record only when the Database holds no
record for that point and technique.
"""

from __future__ import annotations

from datetime import datetime
from typing import Dict, Iterable, List, NamedTuple, Optional, Tuple

from spm_report.decode import (
    BITS,
    UNCONFIRMED,
    Record,
    UnreadableRecord,
    marker_bits,
    parse_record,
    readable_record,
)
from spm_report.measurement_catalog import (
    CANONICAL,
    FAMILY_OF_KIND,
    NEED_SAMPLE,
    NO_RECORDS,
    READABLE,
    VALUE_NAMES,
    VERIFIED,
    kind_of,
    read_record,
    record_bytes,
)
from spm_report.model import setup_name


class Verdict(NamedTuple):
    point: str
    assignment: int
    technique: str
    item: str
    status: str  # READABLE, NEED_SAMPLE (不支持) or NO_RECORDS (无记录)
    reading: Optional[float]
    measured_at: Optional[datetime]
    reason: str

    @property
    def is_readable(self) -> bool:
        return self.status == READABLE


PointTechnique = Tuple[str, int]  # (测点号, 技术序号)


def audit_items(
    techniques: Iterable[dict], records: Iterable[dict]
) -> List[Verdict]:
    """techniques: {point, assignment, tech_name}; records: {point, assignment,
    measured_at, symcache}. Records of a technique MPKT_TECH does not list are
    audited too, under the name the report uses, 「测量技术 序号」."""
    names: Dict[PointTechnique, str] = {}
    for row in techniques:
        key = (str(row["point"]), int(row["assignment"]))
        names.setdefault(key, setup_name(row.get("tech_name"), key[1]))
    found: Dict[PointTechnique, List[dict]] = {}
    for row in records:
        key = (str(row["point"]), int(row["assignment"]))
        found.setdefault(key, []).append(row)
        names.setdefault(key, setup_name(None, key[1]))
    out: List[Verdict] = []
    for key in sorted(names, key=lambda k: (_point_order(k[0]), k[1])):
        rows = sorted(
            found.get(key, []),
            key=lambda r: r.get("measured_at") or datetime.min,
            reverse=True,
        )
        out += _audit_technique(key, names[key], rows)
    return out


def _point_order(point: str):
    return (0, int(point), "") if point.isdigit() else (1, 0, point)


class _Technique(NamedTuple):
    point: str
    assignment: int
    title: str
    kind: Optional[int]
    rows: List[dict]  # newest first
    values: List[Dict[str, float]]  # what each row reads, decoded once


def _audit_technique(
    key: PointTechnique, title: str, rows: List[dict]
) -> List[Verdict]:
    blobs = [record_bytes(r.get("symcache")) for r in rows]
    newest_rec = next(filter(None, map(parse_record, blobs)), None)
    kind = kind_of(title, newest_rec.family if newest_rec else None)
    point, assignment = key
    technique = _Technique(
        point,
        assignment,
        title,
        kind,
        rows,
        [read_record(b, title)[1] for b in blobs],
    )
    fields = VERIFIED[kind] if kind is not None else []
    items = [label for _, label, _ in fields]
    keys = {label: k for k, label, _ in fields}
    for token in VALUE_NAMES.findall(title):
        label = CANONICAL[token.lower()]
        if label not in items:
            items.append(label)
    return [
        _audit_item(technique, label, keys.get(label))
        for label in items or [title]
    ]


def _audit_item(technique: _Technique, label: str, value_key) -> Verdict:
    point, assignment, title = (
        technique.point,
        technique.assignment,
        technique.title,
    )

    def verdict(status, reading=None, when=None, reason=""):
        return Verdict(
            point, assignment, title, label, status, reading, when, reason
        )

    if not technique.rows:
        return verdict(
            NO_RECORDS,
            reason=f"库里没有测点 {point} 技术 {assignment} 的记录",
        )
    for row, values in zip(technique.rows, technique.values):
        if value_key in values:
            return verdict(READABLE, values[value_key], row.get("measured_at"))
    newest = technique.rows[0]
    where = (
        f"测点 {point} 技术 {assignment} 最新一条记录"
        f"（{_when(newest.get('measured_at'))}，共 {len(technique.rows)} 条）"
    )
    why = _why_item_missing(newest, technique, label)
    return verdict(
        NEED_SAMPLE, when=newest.get("measured_at"), reason=f"{where}：{why}"
    )


def _when(at) -> str:
    return at.strftime("%Y-%m-%d %H:%M:%S") if at else "没有时间"


def _why_item_missing(row: dict, technique: _Technique, label: str) -> str:
    if row.get("symcache") is None:
        return "没有 SymCache，数值不在 measva / MR_OLD3 里"
    try:
        record = readable_record(record_bytes(row["symcache"]))
    except UnreadableRecord as e:
        return str(e)
    title, kind, family = technique.title, technique.kind, record.family
    if kind is None and label == title:
        return f"不知道类别 {family} 的「{title}」存的是什么值，不读"
    if kind is None:
        return (
            f"类别 {family} 的记录里，名称「{title}」中的 "
            f"{label} 这一位还没用真实读数核对过，不读"
            + _unconfirmed_bits(record)
        )
    if FAMILY_OF_KIND.get(kind) != family:
        return f"这条是类别 {family} 的记录，{label} 不在这一类里"
    if label not in {verified for _, verified, _ in VERIFIED[kind]}:
        return f"类别 {family} 的记录里没有核对过的 {label}，不读"
    bit = _bit_of(family, kind, label)
    if bit in marker_bits(record.marker):
        return (
            f"标记里第 {bit} 位置了 1，但那里没有能读的数（不是有限的数，或记录在那里断了），"
            "更早的记录里也没有"
        )
    return f"标记里第 {bit} 位没置 1，这条记录没存 {label}，更早的记录里也没有"


def _unconfirmed_bits(record: Record) -> str:
    stored = marker_bits(record.marker)
    present = [b for b in UNCONFIRMED.get(record.family, ()) if b in stored]
    if not present:
        return ""
    return f"（记录里存了第 {'、'.join(map(str, present))} 位）"


def _bit_of(family: int, kind: int, label: str) -> int:
    value_key = next(
        k for k, verified, _ in VERIFIED[kind] if verified == label
    )
    return BITS[family][value_key]
