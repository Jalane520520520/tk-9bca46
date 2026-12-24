"""Never infer a field from a plausible number; the XLS file is actually OOXML."""

import csv
import datetime as dt
import io
import re
import struct
import zipfile
from pathlib import Path
from xml.etree import ElementTree

ROOT = Path(__file__).resolve().parents[1]


SHEET = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
EXCEL_DAY_ZERO = dt.datetime(1899, 12, 30)
TRUTH_FILES = ("所有测点最近两条data.csv", "无标题.csv")


def _column(cell_ref):
    """A1 -> 0, AB7 -> 27: the letters of a cell reference as a column index."""
    index = 0
    for letter in re.match(r"[A-Z]+", cell_ref).group():
        index = index * 26 + ord(letter) - ord("A") + 1
    return index - 1


def workbook_rows(data):
    """The first sheet of an OOXML workbook as lists of cell values, with the standard
    library only (no openpyxl on the CI machines): text cells read through the shared
    strings, every other cell as a float."""
    with zipfile.ZipFile(io.BytesIO(data)) as book:
        shared = [
            "".join(t.text or "" for t in item.iter(SHEET + "t"))
            for item in ElementTree.fromstring(
                book.read("xl/sharedStrings.xml")
            )
        ]
        sheet = ElementTree.fromstring(book.read("xl/worksheets/sheet1.xml"))
    for row in sheet.iter(SHEET + "row"):
        values = {}
        for cell in row.iter(SHEET + "c"):
            value = cell.find(SHEET + "v")
            if value is None:
                continue
            values[_column(cell.get("r"))] = (
                shared[int(value.text)]
                if cell.get("t") == "s"
                else float(value.text)
            )
        yield [values.get(i) for i in range(max(values, default=-1) + 1)]


def _measured_at(day_serial, day_fraction):
    """Excel's DATE and TIME cells as one datetime, to the second like the export."""
    return EXCEL_DAY_ZERO + dt.timedelta(
        days=day_serial, seconds=round(day_fraction * 86400)
    )


def export_files():
    """{file name: text} of the two Readings files of the export in notes/."""
    return {
        name: (ROOT / "notes" / name).read_text(encoding="utf-8-sig")
        for name in TRUTH_FILES
    }


def matched_truth(files=None):
    """(workbook rows, [(workbook row, export row)]) for the Readings in both.

    files is {file name: text} of the export's Readings files; by default notes/."""
    files = files or export_files()
    rows = workbook_rows((ROOT / "notes/1008数据.xls").read_bytes())
    headings = next(rows)
    truth = [
        dict(zip(headings, row + [None] * (len(headings) - len(row))))
        for row in rows
        if row and row[0]
    ]
    raw = []
    for filename in TRUTH_FILES:
        raw.extend(
            csv.DictReader(io.StringIO(files[filename].lstrip("\ufeff")))
        )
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
            _measured_at(row["DATE"], row["TIME"]),
        )
        if key in index:
            matches.append((row, index[key]))
    return truth, matches


def main():
    truth, matches = matched_truth()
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
