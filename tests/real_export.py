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
MACHINE = "YM-7001A"
DAY_1, DAY_2 = "2026-08-11", "2026-08-12"


def export_files(edit: Optional[Callable[[str, str], str]] = None) -> dict:
    files: dict = {}
    for part in sorted(FOLDER.glob("*.csv")):
        name = part.name.split(".part")[0].removesuffix(".csv") + ".csv"
        text = part.read_bytes().decode("utf-8")
        if name in files:
            text = text.split("\r\n", 1)[1]
        files[name] = files.get(name, "") + text
    if edit:
        files = {n: edit(n, t) for n, t in files.items()}
    return files


def write_notes(folder: Path, edit=None) -> Path:
    notes = Path(folder) / "notes"
    notes.mkdir(parents=True, exist_ok=True)
    for name, text in export_files(edit).items():
        (notes / name).write_bytes(text.encode("utf-8"))
    return notes


def real_source(folder: Path, edit=None) -> csvdump.CsvSource:
    notes = write_notes(folder, edit)
    with mock.patch.object(csvdump, "NOTES", notes):
        return csvdump.CsvSource()


def real_machine(number: str = MACHINE, **changed) -> Machine:
    with tempfile.TemporaryDirectory() as folder:
        found = next(
            m
            for m in real_source(Path(folder)).list_machines(DATABASE)
            if m.no == number
        )
    return dataclasses.replace(found, **changed)


def one_value_changed(source, machine_no, point_no, technique, value):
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


POINT = f"{MACHINE}-10"
SECOND = "SITEDB"
CHANGED = 4.8
RENAMED = "D-00002"


def rename_in_machine_table(name: str, text: str) -> str:
    return text.replace("D-00001", RENAMED) if name == "设备表.csv" else text


class Databases:
    is_mock = False
    label = "两个数据库：BONM 的真实导出，和改了两个值的同一份"

    def __init__(self, folder: Path, edit_both=None):
        folder = Path(folder)
        edit_both = edit_both or (lambda name, text: text)
        self.copies = {
            DATABASE: real_source(folder / "first", edit_both),
            SECOND: real_source(
                folder / "second",
                edit=lambda name, text: rename_in_machine_table(
                    name, edit_both(name, text)
                ),
            ),
        }
        one_value_changed(
            self.copies[SECOND], MACHINE, POINT, "速度 RMS", CHANGED
        )
        self.names = list(self.copies)

    def list_databases(self):
        return list(self.names)

    def list_machines(self, database):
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
