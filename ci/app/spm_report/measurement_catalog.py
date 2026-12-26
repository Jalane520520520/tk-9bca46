from __future__ import annotations

import re
from collections import Counter
from typing import List, NamedTuple, Optional

from spm_report.decode import (
    ENVELOPE,
    SHOCK,
    VIBRATION,
    decode_symcache,
    looks_valid,
    parse_record,
)

VERIFIED = {
    1: [("HDm", "HDm", "HDn"), ("HDc", "HDc", "HDn")],
    2: [
        ("位移Rms", "位移 Rms", "µm"),
        ("速度Rms", "速度 RMS", "mm/sec"),
        ("加速度Rms", "加速度 Rms", "m/s²"),
        ("速度峰值", "速度峰值", "mm/sec"),
        ("速度峰峰值", "速度峰峰值", "mm/sec"),
    ],
    3: [
        ("位移Rms", "位移 Rms（加速度）", "µm"),
        ("速度Rms", "速度 RMS（加速度）", "mm/sec"),
        ("加速度Rms", "加速度 Rms（加速度）", "m/s²"),
        # 加速度记录里这两个位存的是加速度的峰值：FSTG 819 条，峰值 ÷ 加速度 Rms 的倍数都对得上 m/s²（12-15）
        ("速度峰值", "峰值（加速度）", "m/s²"),
        ("速度峰峰值", "峰峰值（加速度）", "m/s²"),
    ],
    4: [("HDrp", "HDrp", "dB")],
}
VALUE_NAMES = re.compile(
    r"(?<![A-Za-z])(HDm|HDc|HDrp|LR|HR|dBm|dBc)(?![A-Za-z])", re.I
)
CANONICAL = {
    s.lower(): s for s in ("HDm", "HDc", "HDrp", "LR", "HR", "dBm", "dBc")
}
SHOCK_PULSE = ("HDm", "HDc", "LR", "HR", "dBm", "dBc")
NEED_SAMPLE = "不支持"
NO_RECORDS = "无记录"
KIND_NAMES = {1: "冲击脉冲", 2: "振动速度", 3: "振动加速度", 4: "高清包络"}
ALARM_KINDS = (
    1,
    2,
    4,
)  # 振动加速度 Items can be ticked but take no Alarm value
DEFAULT_ITEMS = ("HDm", "HDc", "速度 RMS", "HDrp")


class Item(NamedTuple):
    """One kind of Reading that can be ticked (GLOSSARY: Item)."""

    label: str
    unit: str
    technique: str  # its Measuring technique, as the page names it
    can_have_alarm_values: (
        bool  # an Admin can set Alarm values on it, so it gets Warning marks
    )


_ITEMS = {
    label: Item(label, unit, KIND_NAMES[kind], kind in ALARM_KINDS)
    for kind, fields in VERIFIED.items()
    for _, label, unit in fields
}


def item(label: str) -> Optional[Item]:
    return _ITEMS.get(label)


def alarm_items() -> List[Item]:
    """The Items that take Alarm values, in the order the Reports list them."""
    return [i for i in _ITEMS.values() if i.can_have_alarm_values]


def category(assignment, title=""):
    tokens = {CANONICAL[m.lower()] for m in VALUE_NAMES.findall(title or "")}
    low = (title or "").lower()
    if "HDrp" in tokens or "高清包络" in title:
        return "高清包络"
    if "振动加速度" in title or "acceleration" in low:
        return "振动加速度"
    if "振动速度" in title or "velocity" in low:
        return "振动速度"
    if tokens & set(SHOCK_PULSE) or "冲击脉冲" in title:
        return "冲击脉冲"
    return title or f"测量技术 {assignment}"


def display_groups(groups):
    out = {}
    for g in groups:
        cat = KIND_NAMES.get(g.get("kind")) or category(
            g["assignment"], g["name"]
        )
        d = out.setdefault(
            cat, {"name": cat, "setups": [], "values": [], "reason": ""}
        )
        d["setups"].append(g["name"])
        seen = {v["label"]: i for i, v in enumerate(d["values"])}
        for v in g["values"]:
            if v["label"] not in seen:
                seen[v["label"]] = len(d["values"])
                d["values"].append(dict(v))
            elif _rank(v) > _rank(d["values"][seen[v["label"]]]):
                d["values"][seen[v["label"]]] = dict(v)
        if g["reason"] and not d["values"] and d["reason"] != NEED_SAMPLE:
            d["reason"] = g["reason"]
    for d in out.values():
        if d["name"] != "冲击脉冲":
            continue
        have = {v["label"]: v for v in d["values"]}
        absent = (
            NEED_SAMPLE
            if any(v["reason"] == NEED_SAMPLE for v in d["values"])
            else NO_RECORDS
        )
        six = [
            have.pop(label, None)
            or {
                "key": label,
                "label": label,
                "unit": "",
                "supported": False,
                "reason": absent,
            }
            for label in SHOCK_PULSE
        ]
        d["values"] = six + list(have.values())
        d["reason"] = ""
    return list(out.values())


def _rank(value):
    return (
        2 if value["supported"] else 1 if value["reason"] == NEED_SAMPLE else 0
    )


def kind_of(title="", family=None):
    title = title or ""
    tokens = {CANONICAL[m.lower()] for m in VALUE_NAMES.findall(title)}
    if tokens & {"LR", "HR", "dBm", "dBc"}:
        return None
    if family is None:
        family = {
            "冲击脉冲": SHOCK,
            "振动速度": VIBRATION,
            "振动加速度": VIBRATION,
            "高清包络": ENVELOPE,
        }.get(category(0, title))
    if family == VIBRATION:
        return 3 if category(0, title) == "振动加速度" else 2
    return {SHOCK: 1, ENVELOPE: 4}.get(family)  # pyright: ignore[reportArgumentType]


def _bytes(raw):
    if isinstance(raw, str):
        try:
            return bytes.fromhex(raw)
        except ValueError:
            return b""
    return bytes(raw or b"")


def read_record(raw, title=""):
    raw = _bytes(raw)
    rec = parse_record(raw)
    kind = kind_of(
        title or (rec.title if rec else ""), rec.family if rec else None
    )
    values = decode_symcache(raw) if kind else {}
    if not looks_valid(values):
        values = {}
    fields = list(VERIFIED.get(kind, []))  # pyright: ignore[reportArgumentType, reportCallIssue]
    known = {"RPM"} | {key for key, _, _ in fields}
    return fields, {key: v for key, v in values.items() if key in known}


def has_missing_items(title, blobs):
    """这些记录里，这项技术还有没有没找到的值；一条能读的都没有也算缺。"""
    wanted, found = set(), set()
    for blob in blobs:
        fields, values = read_record(blob, title)
        wanted.update(key for key, _, _ in fields)
        found.update(values)
    if wanted:
        return not wanted <= found
    return any(blobs) and not any(parse_record(b) for b in blobs)


def user_unit(point_data, name):
    """用户自定义的值（如 轴承温度）的单位：测点设置 MPKT.MpData 里，名称后面紧跟着单位，
    都是「2 字节字数 + 文字」。找不到就返回空，不猜。"""
    data, name = bytes(point_data or b""), (name or "").strip()
    if not name:
        return ""
    head = len(name).to_bytes(2, "little") + name.encode("utf-16le")
    at = data.find(head)
    if at < 0:
        return ""
    at += len(head)
    size = int.from_bytes(data[at : at + 2], "little")
    raw = data[at + 2 : at + 2 + 2 * size]
    if not 0 < size <= 16 or len(raw) != 2 * size:
        return ""
    unit = raw.decode("utf-16le", "replace").strip()
    return unit if unit.isprintable() and "\ufffd" not in unit else ""


def technique_names(pairs):
    """{assignment: the name most Measuring points give it}, from (assignment, name) pairs."""
    seen = {}
    for assignment, name in pairs:
        seen.setdefault(int(assignment), Counter())[str(name).strip()] += 1
    return {a: c.most_common(1)[0][0] for a, c in sorted(seen.items())}


def build_catalog(techniques, records):
    groups = {}
    units = {}
    for row in techniques:
        key = (int(row["assignment"]), str(row.get("tech_name") or "").strip())
        groups.setdefault(key, [])
    for row in records:
        a = int(row["assignment"])
        title = str(row.get("tech_name") or "").strip()
        targets = [
            key
            for key in groups
            if key[0] == a and (not title or key[1] == title)
        ]
        if not targets:
            targets = [(a, title or f"测量技术 {a}")]
        for key in targets:
            blobs = groups.setdefault(key, [])
            if row.get("user_unit"):
                units[key] = row["user_unit"]
                continue
            if row.get("symcache"):
                blobs.append(_bytes(row["symcache"]))
            elif row.get("elsewhere"):
                blobs.append(b"")
    out = []
    for (a, title), blobs in groups.items():
        if (a, title) in units:
            value = {
                "key": title,
                "label": title,
                "short": title,
                "unit": units[a, title],
                "supported": True,
                "reason": "",
            }
            out.append(
                {
                    "assignment": a,
                    "name": title,
                    "kind": None,
                    "values": [value],
                    "reason": "",
                }
            )
            continue
        kinds = {}
        for blob in blobs:
            rec = parse_record(blob)
            if rec:
                kinds.setdefault(kind_of(title, rec.family), []).append(blob)
        for kind, found in (kinds or {kind_of(title): []}).items():
            readable = set()
            for blob in found:
                readable.update(read_record(blob, title)[1])
            out.append(
                _group(
                    a,
                    title,
                    kind,
                    readable,
                    NEED_SAMPLE if blobs else NO_RECORDS,
                )
            )
    return out


def _group(a, title, kind, readable, missing):  # noqa: PLR0913
    values = []
    for key, label, unit in VERIFIED.get(kind, []):
        present = key in readable
        values.append(
            {
                "key": key,
                "label": label,
                "unit": unit,
                "supported": present,
                "short": label.split("（")[0] if kind == 3 else label,
                "reason": "" if present else missing,
            }
        )
    known = {v["label"] for v in values}
    for token in VALUE_NAMES.findall(title):
        label = CANONICAL[token.lower()]
        if label not in known:
            values.append(
                {
                    "key": label,
                    "label": label,
                    "unit": "",
                    "supported": False,
                    "reason": missing,
                }
            )
            known.add(label)
    return {
        "assignment": a,
        "name": title,
        "kind": kind,
        "values": values,
        "reason": "" if values else missing,
    }


def catalog_for(src, db):
    """The tick list's groups for one Database: what the Source reads, or, from a Source
    that only names its techniques, the groups those names stand for."""
    get = getattr(src, "measurement_catalog", None)
    if get:
        return get(db)
    return build_catalog(
        [
            {"assignment": a, "tech_name": name}
            for a, name in _named_techniques(src, db).items()
        ],
        [],
    )


def _named_techniques(src, db) -> dict:
    get = getattr(src, "techniques", None)
    try:
        return get(db) if get and db else {}
    except Exception:  # noqa: BLE001
        return {}


def tickable_items(src, db):
    """(label, unit) of every Item the Database can give, in the order of its groups;
    where two Assignments give one label, the first unit wins."""
    result = {}
    for group in catalog_for(src, db):
        for value in group["values"]:
            if value["supported"]:
                result.setdefault(value["label"], value["unit"])
    return list(result.items())
