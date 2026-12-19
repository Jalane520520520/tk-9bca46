"""A slice of the Client's real Database export, read by the app's own CsvSource.

tests/fixtures/bonm_export_2026-10-08 holds the whole of notes/*.csv, the export of the BONM
Database (Readings of 2026-08-11 and 08-12): its 4 Machines (YM-7001 主齿轮箱, YM-7001A 分配箱,
PG-7006 熔融泵齿轮箱, D-00001 测试), 24 points, 140 Readings rows (plus the 20 rows of the history file 无标题.csv, 12 of them not
in the 140) and 96 measuring-technique rows. Only the export's picture blobs (MpData, data_hex:
columns CsvSource never reads) are left out, and
the Readings file is split into parts for the 20 KB file limit. notes/*.csv itself is
git-ignored, so CI has no copy of it; tests/conftest.py points every CsvSource at this recorded
copy. Recorded rows live in the private repo for CI and never in the installer (Jalane 12-18).

A test starts from this copy and changes only the one value under test:
- edit= changes the text of one export file (a Machine number, a name);
- one_value_changed() changes the value of one Reading.
"""

from __future__ import annotations

import dataclasses
from pathlib import Path
from typing import Callable, Optional
from unittest import mock

from spm_report.sources import csvdump

FOLDER = Path(__file__).parent / "fixtures" / "bonm_export_2026-10-08"
DATABASE = "BONM"
MACHINE = "YM-7001A"  # two days of Readings: 2026-08-11 and 08-12
DAY_1, DAY_2 = "2026-08-11", "2026-08-12"


def export_files(edit: Optional[Callable[[str, str], str]] = None) -> dict:
    """{file name: text} of the export, parts joined, after edit(name, text)."""
    files: dict = {}
    for part in sorted(FOLDER.glob("*.csv")):
        name = part.name.split(".part")[0].removesuffix(".csv") + ".csv"
        text = part.read_bytes().decode("utf-8")  # keep the export's CRLF
        if name in files:
            text = text.split("\r\n", 1)[1]
        files[name] = files.get(name, "") + text
    if edit:
        files = {n: edit(n, t) for n, t in files.items()}
    return files


def write_notes(folder: Path, edit=None) -> Path:
    """Copy the export into folder/notes as the app reads it; returns that folder."""
    notes = Path(folder) / "notes"
    notes.mkdir(parents=True, exist_ok=True)
    for name, text in export_files(edit).items():
        (notes / name).write_bytes(text.encode("utf-8"))
    return notes


def real_source(folder: Path, edit=None) -> csvdump.CsvSource:
    """The app's CsvSource over the export copied into folder (read once, when built)."""
    notes = write_notes(folder, edit)
    with mock.patch.object(csvdump, "NOTES", notes):
        return csvdump.CsvSource()


def one_value_changed(source, machine_no, point_no, technique, value):
    """The newest Reading of technique at point_no on machine_no reads value; all else real."""
    real = source.readings

    def readings(database, machine):
        rows = real(database, machine)
        if machine.no != machine_no:
            return rows
        mine = [
            i
            for i, r in enumerate(rows)
            if r.point_no == point_no
            and r.technique == technique
            and r.measured_at is not None
        ]
        newest = max(mine, key=lambda i: rows[i].measured_at)
        rows[newest] = dataclasses.replace(rows[newest], value=value)
        return rows

    source.readings = readings
    return source
