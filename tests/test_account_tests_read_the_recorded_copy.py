import importlib
import inspect
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from spm_report import web_state
from tests import real_export
from tests.described_support import Live
from tests.real_export import DATABASE, MACHINE, RENAMED, SECOND
from tests.real_web import RealDatabase, RealWeb, RecordedDatabases
from tests.web_support import Src, Web

TESTS = Path(__file__).parent
ACCOUNT_FILES = (
    "test_web_login_pages.py",
    "test_web_admin_pages.py",
    "test_access_*.py",
    "test_account*.py",
    "test_*password*.py",
    "test_login_*.py",
    "test_reset_admin.py",
    "test_operator_*.py",
    "test_skeleton_accounts.py",
)
ACCESS_CLASSES_BESIDE_OTHER_BATCHES = {
    "test_described_checks": ("PermissionMatrix",),
    "test_web_structure": ("WhoMayAsk", "AdminVerifiedAtTheHandlersTime"),
    "test_web_server": ("AccessRoutes", "VerifiedState"),
}


def account_test_classes():
    names = sorted(
        {p.stem for pattern in ACCOUNT_FILES for p in TESTS.glob(pattern)}
    )
    for name in names:
        module = importlib.import_module(f"tests.{name}")
        for _, cls in inspect.getmembers(module, inspect.isclass):
            if cls.__module__ == module.__name__:
                yield cls
    for name, cls_names in ACCESS_CLASSES_BESIDE_OTHER_BATCHES.items():
        module = importlib.import_module(f"tests.{name}")
        for cls_name in cls_names:
            yield getattr(module, cls_name)


class NoAccountTestReadsTheFake(unittest.TestCase):
    def test_every_account_and_access_test_with_a_source_reads_the_recorded_copy(
        self,
    ):
        on_the_fake = [
            f"{cls.__module__}.{cls.__name__}"
            for cls in account_test_classes()
            if issubclass(cls, (Web, Live))
            and not issubclass(cls, RealDatabase)
        ]
        self.assertEqual(on_the_fake, [])

    def test_every_account_file_and_named_access_class_is_read(self):
        found = {cls.__name__ for cls in account_test_classes()}
        self.assertLessEqual(
            {
                "AdminPage",
                "DbForm",
                "AdminSetsPasswords",
                "LoginsEnd",
                "LoginPageTiming",
                "OperatorDbTest",
                "TrialAccountTest",
                *(
                    cls_name
                    for cls_names in ACCESS_CLASSES_BESIDE_OTHER_BATCHES.values()
                    for cls_name in cls_names
                ),
            },
            found,
        )


class ThePagesReadTheRecordedCopy(RealWeb):
    def test_the_source_is_the_export_of_bonm_and_sitedb_not_the_fake(self):
        source = web_state.STATE["source"]
        self.assertNotIsInstance(source, Src)
        self.assertEqual(source.list_databases(), [DATABASE, SECOND])
        self.assertEqual(
            [m.no for m in source.list_machines(DATABASE)],
            ["YM-7001", MACHINE, "PG-7006", "D-00001"],
        )

    def test_each_database_asked_for_its_machines_is_listed_in_order(self):
        self.src.list_machines(SECOND)
        self.src.list_machines(DATABASE)
        self.assertEqual(self.src.asked, [SECOND, DATABASE])

    def test_an_edit_reaches_the_pages_and_both_databases_and_keeps_sitedbs_rename(
        self,
    ):
        self.use_export(
            lambda name, text: "\r\n".join(
                line for line in text.split("\r\n") if "PG-7006" not in line
            )
        )
        source = web_state.STATE["source"]
        self.assertIs(source, self.src)
        first = [m.no for m in source.list_machines(DATABASE)]
        second = [m.no for m in source.list_machines(SECOND)]
        self.assertEqual(first, ["YM-7001", MACHINE, "D-00001"])
        self.assertEqual(second, ["YM-7001", MACHINE, RENAMED])


class TheLiveServerReadsTheRecordedCopy(RealDatabase, Live):
    def test_the_server_reads_the_recorded_copy(self):
        self.assertIsInstance(web_state.STATE["source"], RecordedDatabases)
        self.assertIsInstance(self.src, real_export.Databases)


if __name__ == "__main__":
    unittest.main()
