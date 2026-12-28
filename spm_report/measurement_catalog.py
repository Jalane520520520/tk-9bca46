from __future__ import annotations

import re
from collections import Counter

from spm_report.decode import (
    ENVELOPE,
    LR_HR,
    SHOCK,
    VIBRATION,
    decode_symcache,
    looks_valid,
    parse_record,
    unpack_dbm_dbc,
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
    # 单位：项目资料里没有写 LR、HR 的单位，和 dBm、dBc 一样空着，不猜
    5: [("LR", "LR", ""), ("HR", "HR", "")],
}
VALUE_NAMES = re.compile(
    r"(?<![A-Za-z])(HDm|HDc|HDrp|LR|HR|dBm|dBc)(?![A-Za-z])", re.I
)
CANONICAL = {
    s.lower(): s for s in ("HDm", "HDc", "HDrp", "LR", "HR", "dBm", "dBc")
}
SHOCK_PULSE = ("HDm", "HDc", "LR", "HR", "dBm", "dBc")
# 一项的三种状态：能读、不支持（有记录但读不出）、无记录（库里没有记录）
READABLE = "能读"
NEED_SAMPLE = "不支持"
NO_RECORDS = "无记录"
KIND_NAMES = {
    1: "冲击脉冲",
    2: "振动速度",
    3: "振动加速度",
    4: "高清包络",
    5: "冲击脉冲",
}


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
    if family == LR_HR:  # 类别 5 已用真实记录核对，标题里有 LR/HR 也照读
        return 5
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
    return None if family is None else {SHOCK: 1, ENVELOPE: 4}.get(family)


def record_bytes(raw):
    if isinstance(raw, str):
        try:
            return bytes.fromhex(raw)
        except ValueError:
            return b""
    return bytes(raw or b"")


def read_record(raw, title=""):
    raw = record_bytes(raw)
    rec = parse_record(raw)
    kind = kind_of(
        title or (rec.title if rec else ""), rec.family if rec else None
    )
    values = decode_symcache(raw) if kind else {}
    if not looks_valid(values):
        values = {}
    fields = list(VERIFIED.get(kind, [])) if kind is not None else []
    known = {"RPM"} | {key for key, _, _ in fields}
    return fields, {key: v for key, v in values.items() if key in known}


def untitled_records(rows):
    """MPKT_TECH 里没有的技术只收能读的类别 5（LR/HR），别的照旧不列。
    名称和报告里一样用「测量技术 序号」，不和同序号、有名称的技术并在一起。"""
    out = []
    for r in rows:
        raw = record_bytes(r["symcache"])
        rec = parse_record(raw)
        if rec and rec.family == LR_HR:
            a = int(r["assignment"])
            out.append(
                {"assignment": a, "tech_name": f"测量技术 {a}", "symcache": raw}
            )
    return out


# 手持读数（MEASRES.dBm_dBc）：单位项目资料里没写，空着，不猜
HANDHELD = [("dBm", "dBm", ""), ("dBc", "dBc", "")]


def handheld_groups(rows):
    """库里至少有一个能读的 dBm_dBc，冲击脉冲下的 dBm、dBc 才可以勾。"""
    if not any(unpack_dbm_dbc(r["packed"]) for r in rows):
        return []
    values = [
        {
            "key": key,
            "label": label,
            "unit": unit,
            "supported": True,
            "short": label,
            "reason": "",
        }
        for key, label, unit in HANDHELD
    ]
    return [
        {
            "assignment": 0,
            "name": "dBm/dBc",
            "kind": 1,
            "values": values,
            "reason": "",
        }
    ]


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
                blobs.append(record_bytes(row["symcache"]))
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


def technique_items(kind, title):
    """(key, label, unit, is_verified) of every Item a technique lists: the
    verified values of its kind, then each value its name names that is not
    among them (key is then the label)."""
    items = [
        (k, label, unit, True) for k, label, unit in VERIFIED.get(kind, [])
    ]
    known = {label for _, label, _, _ in items}
    for token in VALUE_NAMES.findall(title):
        label = CANONICAL[token.lower()]
        if label not in known:
            items.append((label, label, "", False))
            known.add(label)
    return items


def _group(a, title, kind, readable, missing):
    values = []
    for key, label, unit, is_verified in technique_items(kind, title):
        present = is_verified and key in readable
        value = {
            "key": key,
            "label": label,
            "unit": unit,
            "supported": present,
            "reason": "" if present else missing,
        }
        if is_verified:
            value["short"] = label.split("（")[0] if kind == 3 else label
        values.append(value)
    return {
        "assignment": a,
        "name": title,
        "kind": kind,
        "values": values,
        "reason": "" if values else missing,
    }
