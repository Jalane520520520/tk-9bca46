"""Never infer a field from a plausible number; the XLS file is actually OOXML."""

import csv
import datetime as dt
import struct
from io import BytesIO
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def matched_truth(export_folder):
    """Rows of the original Excel matched to the rows of the export in export_folder.

    The Excel is committed in notes/; the export CSVs are git-ignored there, so a
    test hands in the recorded copy (tests/real_export.py) instead.
    """
    import openpyxl

    book = openpyxl.load_workbook(
        BytesIO((ROOT / "notes/1008数据.xls").read_bytes()),
        read_only=True,
        data_only=True,
    )
    try:
        rows = iter(book.active.values)
        headings = next(rows)
        truth = [dict(zip(headings, row)) for row in rows if row[0]]
    finally:
        book.close()
    raw = []
    for filename in ("所有测点最近两条data.csv", "无标题.csv"):
        with (Path(export_folder) / filename).open(encoding="utf-8-sig") as f:
            raw.extend(csv.DictReader(f))
    index = {}
    for row in raw:
        if not row.get("MpNumber"):
            continue
        key = (
            "".join(row["MpNumber"].split()),
            row.get("TechName", ""),
            dt.datetime.strptime(row["DateTime"], "%d/%m/%Y %H:%M:%S"),
        )
        index[key] = row
    matches = []
    for row in truth:
        key = (
            "".join(row["MP_NUMBER"].split()),
            row["ASSIGNMENT"],
            dt.datetime.combine(row["DATE"].date(), row["TIME"]),
        )
        if key in index:
            matches.append((row, index[key]))
    return truth, matches


def main():
    truth, matches = matched_truth(ROOT / "notes")
    fields = [
        ("RPM1", 179),
        ("位移, Rms (RMS)", 183),
        ("速度, Rms (RMS)", 187),
        ("加速度, Rms (RMS)", 191),
        ("峰值 (RMS)", 223),
        ("峰峰值 (RMS)", 227),
    ]
    acceleration = [(t, r) for t, r in matches if r["AssignmentInt"] == "3"]
    assert len(acceleration) >= 8, len(acceleration)
    for title, offset in fields:
        for t, r in acceleration:
            actual = struct.unpack_from(
                "<f", bytes.fromhex(r["symcache_hex"]), offset
            )[0]
            expected = t[title]
            assert abs(actual - expected) < max(1e-7, abs(expected) * 1e-5), (
                title,
                actual,
                expected,
            )
        print(title, "matched", len(acceleration), "offset", offset)
    print(
        "acceleration peak NUMBERS matched; peak UNITS not in workbook: do not enable peaks yet"
    )
    for label in ("LR", "HR", "dBm", "dBc"):
        print(
            label,
            "nonempty cells",
            sum(t.get(label) is not None for t in truth),
        )


if __name__ == "__main__":
    main()
