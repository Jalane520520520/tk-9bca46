"""解析 measva.SymCache 里打包存的测量值。

数值是小端 float32。位置不是固定的：记录里带着技术名称，名称长短会把后面的数整体推移，
所以按记录自己的结构找（2026-12-14 用 160 条 BONM 旧记录 + 32 条 SITEDB 现场记录核对，
每条记录里自带的时间都和 measva.DateTime 一致）：

    版本(1) 记录号(4) 测点号(小于 64 是 0x80+号，1 字节；否则 00 再加 4 字节) 01 3b（版本 07）/ 01 40（版本 08） 技术序号(4)
    测量类别(1) 01 01 名称长度(1) 名称(UTF-16LE) … 测量时间(double) 标记(5) RPM 数值…

版本 07（Condmaster 2022.7.2）时间在名称后 106 字节，版本 08（SITEDB 现场）在 115 字节。
测量类别 = MPKT_TECH.AssType：4 冲击脉冲，0 振动，7 高清包络。技术序号只是测点里的顺序，不代表类别。
"""

from __future__ import annotations

import math
import struct
from datetime import datetime, timedelta
from typing import Dict, NamedTuple, Optional, Union

SHOCK, VIBRATION, ENVELOPE = 4, 0, 7
AFTER_POINT = {7: b"\x01\x3b", 8: b"\x01\x40"}
DATE_AFTER_TITLE = {7: 106, 8: 115}
RPM_AFTER_DATE = 13  # 8 字节时间 + 5 字节标记

# RPM 前的标记是一张清单：00 + 4 字节（小端），每个置 1 的位表示后面存了一个 float32，
# 按位号从小到大连续排。所以一个数的位置 = 它前面有几个位是 1。
BITS = {
    SHOCK: {"RPM": 0, "HDm": 19, "HDc": 20},
    VIBRATION: {
        "RPM": 0,
        "位移Rms": 2,
        "速度Rms": 3,
        "加速度Rms": 4,
        "速度峰值": 12,
        "速度峰峰值": 13,
    },
    ENVELOPE: {"RPM": 0, "HDrp": 24},
}
# 现场记录里见过的位。出现没见过的位时，不能保证它也只占 4 字节，整条不读，不猜。
SEEN = {
    SHOCK: {0, 8, 12, 13, 16, 19, 20, 24, 25, 27, 31},
    VIBRATION: {0, *range(2, 14), 25, 30},
    ENVELOPE: {0, 8, 12, 13, 16, 24, 25},
}


def offsets(family: int, marker: bytes) -> Dict[str, int]:
    if len(marker) != 5 or marker[0] != 0:
        return {}
    mask = int.from_bytes(marker[1:], "little")
    stored = [bit for bit in range(32) if mask >> bit & 1]
    if not set(stored) <= SEEN.get(family, set()):
        return {}
    return {
        name: 4 * stored.index(bit)
        for name, bit in BITS[family].items()
        if bit in stored
    }


class Record(NamedTuple):
    assignment: int
    family: int
    title: str
    measured_at: datetime
    marker: bytes
    rpm_at: int


def parse_record(data: bytes) -> Optional[Record]:
    try:
        after_title = DATE_AFTER_TITLE[data[0]]
        p = 6 if data[5] & 0x80 else 10
        if data[p : p + 2] != AFTER_POINT[data[0]]:
            return None
        assignment = struct.unpack_from("<i", data, p + 2)[0]
        family, length = data[p + 6], data[p + 9]
        if data[p + 7 : p + 9] != b"\x01\x01" or not length & 0x80:
            return None
        start = p + 10
        end = start + 2 * (length & 0x7F)
        title = data[start:end].decode("utf-16le")
        date_at = end + after_title
        days = struct.unpack_from("<d", data, date_at)[0]
        if not 30000 < days < 80000:
            return None
        measured_at = datetime(1899, 12, 30) + timedelta(
            seconds=round(days * 86400)
        )
    except (IndexError, KeyError, struct.error, UnicodeDecodeError):
        return None
    rpm_at = date_at + RPM_AFTER_DATE
    return Record(
        assignment,
        family,
        title,
        measured_at,
        data[date_at + 8 : rpm_at],
        rpm_at,
    )


def _f32(b: bytes, offset: int):
    if offset + 4 > len(b):
        return None
    return struct.unpack_from("<f", b, offset)[0]


def _as_typed(v: float) -> float:
    """The shortest decimal that is this float32 (4.4 stays 4.4, not 4.400000095).
    Not rounded to fewer digits: rounding happens once, when printed (S-45)."""
    packed = struct.pack("<f", v)
    for digits in range(1, 10):
        short = float(f"{v:.{digits}g}")
        try:
            if struct.pack("<f", short) == packed:
                return short
        except OverflowError:  # rounded past the largest float32
            continue
    return v


def decode_symcache(
    data: Union[bytes, str], assignment: Optional[int] = None
) -> Dict[str, float]:
    if isinstance(data, str):
        try:
            data = bytes.fromhex(data)
        except ValueError:
            return {}
    rec = parse_record(data)
    if rec is None or (
        assignment is not None and rec.assignment != int(assignment)
    ):
        return {}
    out = {}
    for name, offset in offsets(rec.family, rec.marker).items():
        v = _f32(data, rec.rpm_at + offset)
        if v is not None and math.isfinite(v):
            out[name] = _as_typed(v)
    return out


def looks_valid(values: Dict[str, float]) -> bool:
    rpm = values.get("RPM")
    return rpm is not None and 0 < rpm < 100000
