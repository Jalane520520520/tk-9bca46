"""解析 measva.SymCache 里打包存的测量值。

数值是小端 float32。位置不是固定的：记录里带着技术名称，名称长短会把后面的数整体推移，
所以按记录自己的结构找（2026-12-14 用 160 条 BONM 旧记录 + 32 条 SITEDB 现场记录核对，
每条记录里自带的时间都和 measva.DateTime 一致）：

    版本(1) 记录号(4) 测点号(小于 64 是 0x80+号，1 字节；否则 00 再加 4 字节) 01 3b（版本 07）/ 01 40（版本 08） 技术序号(4)
    测量类别(1) 01 01 名称长度(1) 名称(UTF-16LE) … 测量时间(double) 标记(5) RPM 数值…

版本 07（Condmaster 2022.7.2）时间在名称后 106 字节，版本 08（SITEDB 现场）在 115 字节。
测量类别 = MPKT_TECH.AssType：4 冲击脉冲，0 振动，7 高清包络，5 LR/HR。技术序号只是测点里的顺序，不代表类别。
类别 5 Condmaster 不写 MPKT_TECH（只写 ONLINE_MPKT），查出来技术名称是空的。
"""

from __future__ import annotations

import math
import struct
from datetime import datetime, timedelta
from typing import Dict, NamedTuple, Optional, Union

SHOCK, VIBRATION, ENVELOPE, LR_HR = 4, 0, 7, 5
AFTER_POINT = {7: b"\x01\x3b", 8: b"\x01\x40"}
DATE_AFTER_TITLE = {7: 106, 8: 115}
# 类别 5 只见过版本 08 的记录（时间也在名称后 115 字节）；版本 07 的样子不知道，不读，不猜。
ONLY_VERSIONS = {LR_HR: {8}}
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
    # 两条真实记录（tests/fixtures/lr_hr_samples）和采集单元日志对过：RPM、LR、HR 都一样。
    # 14、15 位是日志里的 SC_LR、SC_HR，不是 dBm、dBc，不读。
    LR_HR: {"RPM": 0, "LR": 17, "HR": 18},
}
# 现场记录里见过的位。出现没见过的位时，不能保证它也只占 4 字节，整条不读，不猜。
SEEN = {
    SHOCK: {0, 8, 12, 13, 14, 15, 16, 17, 18, 19, 20, 24, 25, 27, 31},
    VIBRATION: {0, *range(2, 14), 25, 30},
    ENVELOPE: {0, 8, 12, 13, 16, 24, 25},
    LR_HR: {0, 8, 12, 13, 14, 15, 17, 18, 25},
}
# 冲击脉冲（类别 4）的 14、15、17、18 位：测点设置里的值名代码减 98，LR(115)=17、HR(116)=18。
# 类别 5 里 17、18 已证明是 LR、HR，14、15 是 SC_LR、SC_HR（不是 dBm、dBc）；
# 类别 4 里这四位是什么还没有一条真实读数核对过。
# 读出来只按位号给我们看，名字不带 LR/HR/dBm/dBc，报告里不出现。
UNCONFIRMED = {SHOCK: (14, 15, 17, 18)}


def offsets(family: int, marker: bytes) -> Dict[str, int]:
    if len(marker) != 5 or marker[0] != 0:
        return {}
    mask = int.from_bytes(marker[1:], "little")
    stored = [bit for bit in range(32) if mask >> bit & 1]
    if not set(stored) <= SEEN.get(family, set()):
        return {}
    out = {
        name: 4 * stored.index(bit)
        for name, bit in BITS[family].items()
        if bit in stored
    }
    for bit in UNCONFIRMED.get(family, ()):
        if bit in stored:
            out[f"unconfirmed_{bit}"] = 4 * stored.index(bit)
    return out


class Record(NamedTuple):
    assignment: int
    family: int
    title: str
    measured_at: datetime
    marker: bytes
    rpm_at: int


class UnreadableRecord(ValueError):
    """这条记录读不出来；消息说是哪一处不对。"""


def parse_record(data: bytes) -> Optional[Record]:
    try:
        return _parse(data)
    except UnreadableRecord:
        return None


def _parse(data: bytes) -> Record:
    try:
        return _parse_layout(data)
    except (IndexError, struct.error):
        raise UnreadableRecord(
            f"记录只有 {len(data)} 字节，没到测量时间就断了"
        ) from None
    except UnicodeDecodeError:
        raise UnreadableRecord("技术名称不是 UTF-16LE 文字") from None


def _parse_layout(data: bytes) -> Record:
    if not data:
        raise UnreadableRecord("SymCache 是空的")
    if data[0] not in AFTER_POINT:
        raise UnreadableRecord(f"版本 {data[0]:02x} 没见过（只见过 07、08）")
    after_title = DATE_AFTER_TITLE[data[0]]
    p = 6 if data[5] & 0x80 else 10
    if data[p : p + 2] != AFTER_POINT[data[0]]:
        raise UnreadableRecord(
            f"测点号后面是 {data[p : p + 2].hex(' ')}，"
            f"版本 {data[0]:02x} 应是 {AFTER_POINT[data[0]].hex(' ')}"
        )
    assignment = struct.unpack_from("<i", data, p + 2)[0]
    family, length = data[p + 6], data[p + 9]
    if data[p + 7 : p + 9] != b"\x01\x01" or not length & 0x80:
        raise UnreadableRecord("测量类别后面不是 01 01 加名称长度")
    if data[0] not in ONLY_VERSIONS.get(family, AFTER_POINT):
        raise UnreadableRecord(
            f"类别 {family} 只见过版本 08 的记录，版本 {data[0]:02x} 的不读"
        )
    start = p + 10
    end = start + 2 * (length & 0x7F)
    title = data[start:end].decode("utf-16le")
    date_at = end + after_title
    days = struct.unpack_from("<d", data, date_at)[0]
    if not 30000 < days < 80000:
        raise UnreadableRecord(
            f"测量时间位置上的数 {days:g} 不是 1982–2119 年的日期"
        )
    measured_at = datetime(1899, 12, 30) + timedelta(
        seconds=round(days * 86400)
    )
    rpm_at = date_at + RPM_AFTER_DATE
    return Record(
        assignment,
        family,
        title,
        measured_at,
        data[date_at + 8 : rpm_at],
        rpm_at,
    )


def why_unreadable(data: Union[bytes, str]) -> str:
    """这条记录为什么一个数也读不出来；能读就返回空。"""
    if isinstance(data, str):
        try:
            data = bytes.fromhex(data)
        except ValueError:
            return "SymCache 不是十六进制"
    try:
        rec = _parse(data)
    except UnreadableRecord as e:
        return str(e)
    if rec.family not in BITS:
        return f"测量类别 {rec.family} 没见过（只见过 0、4、5、7）"
    if len(rec.marker) != 5 or rec.marker[0] != 0:
        return f"RPM 前的标记 {rec.marker.hex(' ')} 不是 00 加 4 字节"
    mask = int.from_bytes(rec.marker[1:], "little")
    unseen = sorted(
        bit
        for bit in range(32)
        if mask >> bit & 1 and bit not in SEEN[rec.family]
    )
    if unseen:
        bits = "、".join(map(str, unseen))
        return f"标记里有没见过的位 {bits}，不知道占几个字节，整条不读"
    values = decode_symcache(data)
    if not looks_valid(values):
        return (
            f"RPM 读出来是 {values.get('RPM')}，不在 0–100000 之间，整条不当真"
        )
    return ""


def stored_bits(data: bytes) -> set:
    """标记里置 1 的位号（读不出记录就是空集）。"""
    rec = parse_record(data)
    if rec is None or len(rec.marker) != 5:
        return set()
    mask = int.from_bytes(rec.marker[1:], "little")
    return {bit for bit in range(32) if mask >> bit & 1}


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


def unpack_dbm_dbc(packed) -> Dict[str, int]:
    """手持仪器（或手输）的冲击脉冲读数：MEASRES.dBm_dBc = dBc * 256 + dBm（smallint）。
    真实样本只有一条：1804 = dBm 12、dBc 7。空是 NULL，不是 0。
    负数、低字节 ≥ 128 从没见过，不知道那时 dBm、dBc 怎么存，不读不猜：
    只读 0..32767、低字节 0..127 的值，别的返回空（这一行当没读到）。"""
    if not isinstance(packed, int) or not 0 <= packed <= 32767:
        return {}
    if packed & 0xFF > 127:
        return {}
    return {"dBm": packed & 0xFF, "dBc": packed >> 8}
