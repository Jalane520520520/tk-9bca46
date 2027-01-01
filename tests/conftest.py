import pytest

from spm_report import state_files
from spm_report.sources import csvdump
from tests import machine_state, real_database, real_export
from tests.redteam_app import app  # noqa: F401  the fixture of red-team tests copied here


def pytest_terminal_summary(terminalreporter):
    for line in real_database.SAID:
        terminalreporter.write_line(line)


@pytest.fixture(autouse=True, scope="session")
def _csv_source_reads_the_recorded_export(tmp_path_factory):
    notes = real_export.write_notes(tmp_path_factory.mktemp("export"))
    saved = csvdump.NOTES
    csvdump.NOTES = notes
    yield
    csvdump.NOTES = saved


@pytest.fixture(autouse=True)
def _each_test_has_its_own_machine_state(monkeypatch, tmp_path_factory):
    machine_state.use_own_state(monkeypatch, tmp_path_factory.mktemp("machine"))


@pytest.fixture(autouse=True)
def _each_test_starts_with_no_damaged_file_notice():
    state_files.forget()
    yield
    state_files.forget()
