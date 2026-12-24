import json
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from spm_report import web_dbchoice
from spm_report.sources import sql as sqlmod
from spm_report.sources import sql_errors
from tests.live_app import LiveApp
from tests.real_export import SECOND, Databases


def _err(no_table=False, no_access=False, text="x"):
    e = sqlmod.DbError(text)
    e.no_table, e.no_access = no_table, no_access
    return e


class ClassifyTest(unittest.TestCase):
    def test_missing_table(self):
        self.assertEqual(
            sql_errors.not_spm(Exception("[42S02] 对象名 'COMPREG' 无效。")),
            (True, False),
        )
        self.assertEqual(
            sql_errors.not_spm(Exception("Invalid object name 'COMPREG'.")),
            (True, False),
        )

    def test_cannot_open_database(self):
        self.assertEqual(
            sql_errors.not_spm(
                Exception(
                    '[42000] Cannot open database "CNNC" requested by the login'
                )
            ),
            (False, True),
        )

    def test_network_error_is_not_swallowed(self):
        self.assertEqual(
            sql_errors.not_spm(
                Exception("[08001] Could not open a connection (53)")
            ),
            (False, False),
        )


class SourceToleranceTest(unittest.TestCase):
    class _Src(sqlmod.SqlSource):
        def __init__(self, err):
            self.err, self._cache = err, {}

        def _run(self, *a, **k):
            raise self.err

    def test_non_spm_library_has_no_devices(self):
        self.assertEqual(
            self._Src(_err(no_table=True)).list_machines("CNNC"), []
        )
        self.assertEqual(
            self._Src(_err(no_access=True)).list_machines("CNNC"), []
        )
        self.assertEqual(
            self._Src(_err(no_table=True)).measurement_catalog("CNNC"), []
        )

    def test_network_error_still_raises(self):
        with self.assertRaises(sqlmod.DbError):
            self._Src(_err()).list_machines("CNNC")
        with self.assertRaises(sqlmod.DbError):
            self._Src(_err()).measurement_catalog("CNNC")


class PageTest(LiveApp):
    """On the Client's real Databases (tests/real_export.py)."""

    def make_source(self, folder):
        return Databases(folder)

    def test_failed_refresh_carries_the_reason(self):
        with mock.patch.object(
            web_dbchoice,
            "db_section",
            side_effect=_err(text="连不上主机 10.0.0.5,1433"),
        ):
            got = self.req("POST", "/devices", {"db": SECOND}, "admin")
        self.assertEqual(got.status, 200)
        self.assertIn(
            "无法读取设备列表：连不上主机 10.0.0.5,1433",
            json.loads(got.text)["text"],
        )

    def test_decimals_control_is_labelled_correctly(self):
        home = self.req("GET", "/", who="admin").text
        self.assertIn("<label>小数位数</label>", home)
        self.assertNotIn("<label>测量值</label>", home)


if __name__ == "__main__":
    unittest.main()
