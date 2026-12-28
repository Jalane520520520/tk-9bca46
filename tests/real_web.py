"""The web tests' Database: the Client's Recorded copy, never the fake Src (ticket 36).

The pages read the app's own CsvSource over the recorded BONM export
(tests/real_export.py), as two Databases: BONM, and SITEDB beside it with
D-00001 renamed and one value changed. BONM holds YM-7001 主齿轮箱, YM-7001A
分配箱, PG-7006 熔融泵齿轮箱 and D-00001 测试. A test that needs a value the copy
lacks calls use_export(edit) to change only that value in both Databases; the
PR of ticket 36 lists those cases.
"""

from __future__ import annotations

import tempfile
from pathlib import Path

from spm_report import web_state
from tests import real_export
from tests.web_support import Web


class RecordedDatabases(real_export.Databases):
    """real_export.Databases that lists the Databases asked for their Machines, in order."""

    def __init__(self, folder: Path, edit_both=None):
        super().__init__(folder, edit_both)
        self.asked: list = []

    def list_machines(self, database):
        self.asked.append(database)
        return super().list_machines(database)


class RealDatabase:
    """Mixed into a web test so that its pages read the Recorded copy."""

    tmp: Path

    def make_source(self):
        return RecordedDatabases(Path(tempfile.mkdtemp(dir=self.tmp)))

    def use_export(self, edit):
        """Read the export with edit(name, text) applied to the files of both Databases."""
        self.src = RecordedDatabases(Path(tempfile.mkdtemp(dir=self.tmp)), edit)
        web_state.STATE["source"] = self.src
        return self.src


class RealWeb(RealDatabase, Web):
    """Web, reading the Recorded copy instead of the fake Src."""
