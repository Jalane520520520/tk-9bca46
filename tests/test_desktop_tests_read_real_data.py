"""Ticket 39: the desktop window, launcher, start screen, page script and error-page tests read the
Client's recorded Database export (tests/real_export.py), never the fake, so they cannot drift
back onto MockSource or web_support.Src before ticket 63 deletes them."""

import re
import unittest
from pathlib import Path

HERE = Path(__file__).parent
MOVED = (
    "test_desktop.py",
    "test_launcher.py",
    "test_skeleton_designs.py",
    "test_page_script.py",
    "test_page_alarms.py",  # builds on test_page_script's PageScript and its data
    "test_unexpected_errors.py",
)
# Every way a test reaches the fake: the app's mock source by name, its class, or the in-memory Src.
FAKE = re.compile(
    r"""serve\(\s*["']mock["']|类型\s*=\s*mock|make_source\([^)]*["']mock["']"""
    r"|MockSource|sources\.mock|tests\.fakes|web_support|\bSrc\("
)


class DesktopTestsReadRealData(unittest.TestCase):
    def test_none_of_the_moved_tests_reaches_the_fake(self):
        for name in MOVED:
            with self.subTest(name):
                text = (HERE / name).read_text(encoding="utf-8")
                self.assertEqual(FAKE.findall(text), [])

    def test_the_check_sees_each_way_to_the_fake(self):
        for line in (
            'web.serve("mock", port=0)',
            "类型 = mock",
            'make_source(settings, "mock")',
            "from spm_report.sources.mock import MockSource",
            "from tests import web_support as wb",
            "from tests.fakes import Src",
            "wb.Src(readings={})",
        ):
            with self.subTest(line):
                self.assertTrue(FAKE.search(line))

    def test_the_real_export_is_not_taken_for_the_fake(self):
        for line in (
            'web.serve("csv", port=0)',
            "类型 = csv",
            "real_export.real_source(self.d)",
            "real_export.Databases(folder)",
        ):
            with self.subTest(line):
                self.assertIsNone(FAKE.search(line))


if __name__ == "__main__":
    unittest.main()
