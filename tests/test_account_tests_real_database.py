"""The account and access tests read the Client's real Database, not the fake Src (ticket 36)."""

import inspect
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from spm_report import web_state
from tests import real_export, test_web_admin_pages, test_web_login_pages
from tests.real_export import DATABASE, RENAMED, SECOND
from tests.web_support import RealWeb, Src, Web


class AccountTestsReadTheRealDatabase(RealWeb):
    def test_the_pages_read_the_real_export_not_the_fake(self):
        source = web_state.STATE["source"]
        self.assertNotIsInstance(source, Src)
        self.assertEqual(source.list_databases(), [DATABASE, SECOND])
        self.assertEqual(
            [m.no for m in source.list_machines(DATABASE)],
            ["YM-7001", "YM-7001A", "PG-7006", "D-00001"],
        )

    def test_every_machine_list_asked_for_is_recorded(self):
        self.src.list_machines(SECOND)
        self.src.list_machines(DATABASE)
        self.assertEqual(self.src.asked, [SECOND, DATABASE])

    def test_no_account_or_access_test_class_uses_the_fake(self):
        for module in (test_web_login_pages, test_web_admin_pages):
            for name, cls in inspect.getmembers(module, inspect.isclass):
                if issubclass(cls, Web) and cls.__module__ == module.__name__:
                    self.assertTrue(issubclass(cls, RealWeb), name)


class OneValueChangedInBothDatabases(unittest.TestCase):
    def test_an_edit_changes_both_copies_and_the_second_keeps_its_own_change(
        self,
    ):
        source = real_export.Databases(
            Path(tempfile.mkdtemp()),
            edit=lambda name, text: text.replace("主齿轮箱", "新名"),
        )
        first = {m.no: m.name for m in source.list_machines(DATABASE)}
        second = {m.no: m.name for m in source.list_machines(SECOND)}
        self.assertEqual(first["YM-7001"], "新名")
        self.assertEqual(second["YM-7001"], "新名")
        self.assertIn(RENAMED, second)
        self.assertNotIn(RENAMED, first)


if __name__ == "__main__":
    unittest.main()
