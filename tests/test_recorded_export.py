"""The csv source in every test reads the recorded copy of the real export.

CI has no notes/*.csv: that folder is git-ignored (the Client's Database export is
never committed there and never ships). The recorded copy in tests/fixtures is the
whole export (4 Machines, 24 points, 140 Readings rows and the history file's 12 more) minus
the picture blobs.
"""

from spm_report.config import ROOT
from spm_report.sources import csvdump


def test_the_csv_source_does_not_read_the_git_ignored_notes_folder():
    assert csvdump.NOTES != ROOT / "notes"


def test_the_csv_source_has_the_whole_real_export():
    source = csvdump.CsvSource()
    assert sorted(source.comps) == ["D-00001", "PG-7006", "YM-7001", "YM-7001A"]
    assert len(source.points) == 24
    assert len(source.meas) == 152
    assert len(source.tech) == 96
