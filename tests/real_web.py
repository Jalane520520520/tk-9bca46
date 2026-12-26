"""The web tests' Database: the Client's real one, never a made-up source (ticket 38).

The source is the app's own CsvSource over the recorded BONM export
(tests/real_export.py): 4 Machines, YM-7001A 分配箱 with Readings on 2026-08-11
and 08-12, D-00001 测试 with none. A test that needs a value the export lacks
starts from this copy and changes only that value: use_export(edit) for a text of
one export file, on_site for a Machine's site, catalog_changed for the tick list,
NOT_CONNECTED for no Database at all. The PR of ticket 38 lists those cases.
"""

from __future__ import annotations

import copy
import dataclasses
import tempfile

from spm_report import web_state
from spm_report.sources import NoDatabase
from tests import real_export
from tests.real_export import DATABASE, MACHINE
from tests.real_rows_support import preview_rows
from tests.web_support import F, Web

SECOND_MACHINE = "PG-7006"  # 熔融泵齿轮箱, Readings on 2026-08-11 and 08-12
NO_DATA = "D-00001"  # 测试: in the device list, no Readings at all
NOT_CONNECTED = NoDatabase  # the app's own source when no Database is set up


def real_form(db=DATABASE, machine=(MACHINE,), item=("速度 RMS",), **extra):
    """What the browser sends for a Report of the real Database."""
    return F(db=db, machine=machine, item=item, **extra)


class RealWeb(Web):
    """Web, reading the real Database export instead of a made-up source."""

    def make_source(self):
        return real_export.real_source(self.tmp / "export")

    def use_export(self, edit):
        """Read the export with edit(name, text) applied to one of its files."""
        self.src = real_export.real_source(tempfile.mkdtemp(dir=self.tmp), edit)
        web_state.STATE["source"] = self.src
        return self.src


def point_rows(page, point_no):
    """[technique, unit, value, time] of each preview row under Measuring point point_no."""
    point, out = "", []
    for row in preview_rows(page):
        point = row[0] or point
        if point == point_no:
            out.append(row[2:])
    return out


def on_site(source, sites):
    """The real Machines, with Machine number -> site name from sites; the export has no sites."""
    real = source.list_machines

    def list_machines(database):
        return [
            dataclasses.replace(m, group=sites.get(m.no, m.group))
            for m in real(database)
        ]

    source.list_machines = list_machines
    return source


def catalog_changed(source, change):
    """The real tick list after change(groups) edits a copy of it."""
    real = source.measurement_catalog

    def measurement_catalog(database):
        return change(copy.deepcopy(real(database)))

    source.measurement_catalog = measurement_catalog
    return source


def group_of(catalog, kind):
    """The group of measuring technique family kind in a tick list."""
    return next(g for g in catalog if g["kind"] == kind)


def only_devices_header(name, text):
    """The export with its device table emptied: a Database with no Machines."""
    return text.split("\r\n", 1)[0] + "\r\n" if name == "设备表.csv" else text
