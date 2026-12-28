from __future__ import annotations

import tempfile
from pathlib import Path

from spm_report import web_state
from tests import real_export
from tests.web_support import Web


class RecordedDatabases(real_export.Databases):
    def __init__(self, folder: Path, edit_both=None):
        super().__init__(folder, edit_both)
        self.asked: list = []

    def list_machines(self, database):
        self.asked.append(database)
        return super().list_machines(database)


class RealDatabase:
    tmp: Path

    def make_source(self, edit_both=None):
        return RecordedDatabases(
            Path(tempfile.mkdtemp(dir=self.tmp)), edit_both
        )

    def use_export(self, edit):
        self.src = self.make_source(edit)
        web_state.STATE["source"] = self.src
        return self.src


class RealWeb(RealDatabase, Web):
    pass
