"""Ticket 38: the Report, preview and output tests read the Client's real Database, not a fake.

The fakes stay for other tests (tests/web_support.py Src, spm_report/sources/mock.py
MockSource, the made-up records of tests/rows_per_point_support.py and tests/records.py);
none of the modules below may reach them, directly or through the support module it
uses. Their tables are shared: real_rows_support.py stores real records in the tables
rows_per_point_support.source builds when given no made-up site.
"""

import ast
import unittest
from pathlib import Path

TESTS = Path(__file__).parent
ON_THE_REAL_DATABASE = (
    "test_web_actions.py",
    "test_web_preview.py",
    "test_described_checks.py",
    "test_described_pages.py",
    "test_rows_per_point.py",
    "test_rows_per_point_older_records.py",
    "described_support.py",
    "real_web.py",
    "real_rows_support.py",
)
MADE_UP_RECORDS = {"SITE", "SHOCK", "SPEED", "ENVELOPE", "OLD", "NEW", "stored"}
FAKES = {
    "tests.fakes": None,
    "spm_report.sources.mock": None,
    "tests.web_support": {"Src", "vel", "VELOCITY"},
    "tests.records": {"record"},
    "tests.rows_per_point_support": MADE_UP_RECORDS | {"source"},
}
BUILDS_THE_TABLES = {"real_rows_support.py": {"source"}}


def fakes_reached(path: Path):
    """(module, name) of each fake the file imports; name is None for a whole module."""
    allowed = BUILDS_THE_TABLES.get(path.name, set())
    found = []
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            found += [(a.name, None) for a in node.names if a.name in FAKES]
        elif isinstance(node, ast.ImportFrom) and node.module in FAKES:
            banned = FAKES[node.module]
            found += [
                (node.module, a.name)
                for a in node.names
                if banned is None
                or (a.name in banned and a.name not in allowed)
            ]
    return found


class ReportTestsReadTheRealDatabase(unittest.TestCase):
    def test_no_report_preview_or_output_test_imports_a_fake(self):
        for name in ON_THE_REAL_DATABASE:
            with self.subTest(name):
                self.assertEqual(fakes_reached(TESTS / name), [])

    def test_the_check_finds_a_fake_when_one_is_imported(self):
        for name in ("test_web_choices.py", "test_per_database.py"):
            with self.subTest(name):
                self.assertNotEqual(fakes_reached(TESTS / name), [])
