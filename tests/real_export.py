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
import tempfile
from pathlib import Path
from typing import Callable, Optional
from unittest import mock

from spm_report.measurement_catalog import build_catalog
from spm_report.model import Machine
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


def real_machine(number: str = MACHINE, **changed) -> Machine:
    """Machine `number` as the recorded export has it; `changed` sets only the fields a test is about."""
    with tempfile.TemporaryDirectory() as folder:
        found = next(
            m
            for m in real_source(Path(folder)).list_machines(DATABASE)
            if m.no == number
        )
    return dataclasses.replace(found, **changed)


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


POINT = (
    f"{MACHINE}-10"  # real Readings on both days: 0.0236 (08-11), 0.029 (08-12)
)
SECOND = "SITEDB"  # another Database of the Client's server (tests/real_database.py reads it)
CHANGED = 4.8  # the newest 速度 RMS Reading at POINT in SECOND; in DATABASE it is the real 0.029
RENAMED = (
    "D-00002"  # the Machine D-00001 of the export has this number in SECOND
)


class Databases:
    """A server with two Databases, for the tests of which one an Operator reads.

    DATABASE is the real export. SECOND holds the same recorded rows under the other real
    Database name, with two values changed: the Machine D-00001 is called RENAMED (the device
    list differs) and the newest 速度 RMS Reading at POINT is CHANGED (a Report differs).
    `names` is what the server lists; a test may shorten it. empty(), cannot_read() and
    renumber() make the few cases no recording holds out of these two."""

    is_mock = False
    label = "两个数据库：BONM 的真实导出，和改了两个值的同一份"

    def __init__(self, folder: Path):
        self.folder = folder = Path(folder)
        self.unreadable: dict = {}  # Database name: the DbError its list_machines raises
        self.copies = {
            DATABASE: real_source(folder / "first"),
            SECOND: real_source(
                folder / "second",
                edit=lambda name, text: (
                    text.replace("D-00001", RENAMED)
                    if name == "设备表.csv"
                    else text
                ),
            ),
        }
        one_value_changed(
            self.copies[SECOND], MACHINE, POINT, "速度 RMS", CHANGED
        )
        self.names = list(self.copies)

    def list_databases(self):
        return list(self.names)

    def empty(self, database):
        """The server still lists database, but it holds no Machines (no recording has one)."""
        del self.copies[database]

    def cannot_read(self, database, error):
        """list_machines(database) raises error, as a lost connection or a missing permission does."""
        self.unreadable[database] = error

    def renumber(self, old, new):
        """DATABASE with its Machine `old` numbered `new`: a number no recording holds."""
        self.copies[DATABASE] = real_source(
            Path(tempfile.mkdtemp(dir=self.folder)),
            edit=lambda name, text: (
                text.replace(old, new) if name == "设备表.csv" else text
            ),
        )

    def list_machines(self, database):
        if database in self.unreadable:
            raise self.unreadable[database]
        copy = self.copies.get(database)
        return copy.list_machines(database) if copy else []

    def readings(self, database, machine):
        copy = self.copies.get(database)
        return copy.readings(database, machine) if copy else []

    def techniques(self, database):
        copy = self.copies.get(database)
        return copy.techniques(database) if copy else {}

    def measurement_catalog(self, database):
        copy = self.copies.get(database)
        return (
            copy.measurement_catalog(database)
            if copy
            else build_catalog([], [])
        )

    def close(self):
        pass
