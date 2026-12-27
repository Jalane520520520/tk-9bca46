import io
import sys
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from spm_report import cli
from spm_report.config import Settings
from spm_report.sources.csvdump import CsvSource
from spm_report.sources.sql import SqlSource


class Check(unittest.TestCase):
    def run_cli(self, *argv):
        out, err = io.StringIO(), io.StringIO()
        with (
            mock.patch.object(cli, "load_settings", lambda: Settings()),
            redirect_stdout(out),
            redirect_stderr(err),
        ):
            try:
                code = cli.main(list(argv))
            except SystemExit as e:
                code = e.code
        return code, out.getvalue(), err.getvalue()

    def test_check_on_a_source_that_cannot_check_says_so_and_closes_it(self):
        with mock.patch.object(CsvSource, "close", autospec=True) as close:
            code, _, err = self.run_cli("--source", "csv", "--check")
        self.assertNotEqual(code, 0)
        self.assertIn("--check", err)
        self.assertIn("SQL", err)
        close.assert_called_once()

    def test_check_on_the_sql_source_prints_its_lines(self):
        with mock.patch.object(
            SqlSource, "check", lambda self, database: [f"ok {database}"]
        ):
            code, out, _ = self.run_cli(
                "--source", "sql", "--check", "--database", "D1"
            )
        self.assertEqual((code, out.strip()), (0, "ok D1"))


if __name__ == "__main__":
    unittest.main()
