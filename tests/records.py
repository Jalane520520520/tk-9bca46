import datetime
import struct
from pathlib import Path

from spm_report import decode

LR_HR_SAMPLES = (
    Path(__file__).parent / "fixtures" / "lr_hr_samples_2026-12-16.txt"
)


def lr_hr_samples():
    """工厂库同一个测点 12-16 的三条真实记录，依次是：类别 5（15:51:22）、类别 4（16:09:44）、类别 5（16:21:22）。"""
    return [
        bytes.fromhex(line)
        for line in LR_HR_SAMPLES.read_text(encoding="utf8").split()
    ]


def as_version_7(data):
    """把一条版本 08 的真实记录改成版本 07 的样子：开头 07、测点后 01 3b、时间在名称后 106 字节（少 9 字节）。"""
    rec = decode.parse_record(data)
    assert rec is not None and data[0] == 8
    p = 6 if data[5] & 0x80 else 10
    end = 2 * (data[p + 9] & 0x7F) + p + 10
    return (
        bytes([7])
        + data[1:p]
        + decode.AFTER_POINT[7]
        + data[p + 2 : end]
        + data[end + 9 :]
    )


MARKER = {
    decode.SHOCK: bytes.fromhex("0001001902"),
    decode.VIBRATION: bytes.fromhex("00fd3f0002"),
    decode.ENVELOPE: bytes.fromhex("0001000103"),
}


def record(
    family,
    title,
    values,
    assignment=1,
    version=7,
    point=1,
    marker=None,
    measured_at=datetime.datetime(2026, 1, 1),
):
    point_id = (
        bytes([0x80 | point])
        if point < 64
        else b"\0" + struct.pack("<i", point)
    )
    b = bytearray(
        bytes([version])
        + struct.pack("<i", 7)
        + point_id
        + decode.AFTER_POINT[version]
        + struct.pack("<i", assignment)
        + bytes([family, 1, 1, 0x80 | len(title)])
        + title.encode("utf-16le")
    )
    b += bytes(decode.DATE_AFTER_TITLE[version])
    b += struct.pack(
        "<d",
        (measured_at - datetime.datetime(1899, 12, 30)).total_seconds() / 86400,
    )
    marker = MARKER[family] if marker is None else marker
    b += marker
    rpm_at = len(b)
    b += bytes(60)
    at = decode.offsets(family, marker) or decode.offsets(
        family, MARKER[family]
    )
    for key, value in values.items():
        struct.pack_into("<f", b, rpm_at + at[key], value)
    return bytes(b)


def add_handheld_column(db) -> None:
    """The real MEASRES table has dBm_dBc (handheld dBm/dBc, NULL when none was
    typed). The older tests' tables were made before the app read it: give them the
    column, always empty (no handheld reading), which their inserts by position skip."""
    db.execute(
        "ALTER TABLE MEASRES ADD COLUMN dBm_dBc INT GENERATED ALWAYS AS (NULL) VIRTUAL"
    )
