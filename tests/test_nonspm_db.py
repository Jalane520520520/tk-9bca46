import http.client
import json
import sys
import tempfile
import threading
import unittest
import urllib.parse
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from spm_report import auth, web, web_dbchoice, web_state
from spm_report.sources import sql as sqlmod
from spm_report.sources import sql_errors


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


class PageTest(unittest.TestCase):
    def setUp(self):
        d = Path(tempfile.mkdtemp())
        auth.USERS_PATH = d / "users.json"
        auth.set_password("admin", "pw-123456", role="admin")
        web.Handler.open_after = False
        self.httpd = web.serve("mock", port=0, open_browser=False)
        web_state.STATE["settings"].output_dir = d
        self.port = self.httpd.server_address[1]
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()
        self.addCleanup(self.httpd.shutdown)
        self.ck = self.req(
            "POST", "/login", {"user": "admin", "password": "pw-123456"}
        )[1]

    def req(self, method, path, form=None, cookie=""):
        c = http.client.HTTPConnection("127.0.0.1", self.port)
        body = urllib.parse.urlencode(form or {}, doseq=True)
        c.request(
            method,
            path,
            body if form is not None else None,
            {
                "Content-Type": "application/x-www-form-urlencoded",
                "Cookie": cookie,
            },
        )
        r = c.getresponse()
        out = (
            r.status,
            (r.getheader("Set-Cookie") or "").split(";")[0],
            r.read().decode("utf-8"),
        )
        c.close()
        return out

    def test_failed_refresh_carries_the_reason(self):
        with mock.patch.object(
            web_dbchoice,
            "db_section",
            side_effect=_err(text="连不上主机 10.0.0.5,1433"),
        ):
            st, _, body = self.req("POST", "/devices", {"db": "BONM"}, self.ck)
        self.assertEqual(st, 200)
        self.assertIn(
            "无法读取设备列表：连不上主机 10.0.0.5,1433",
            json.loads(body)["text"],
        )

    def test_decimals_control_is_labelled_correctly(self):
        home = self.req("GET", "/", None, self.ck)[2]
        self.assertIn("<label>小数位数</label>", home)
        self.assertNotIn("<label>测量值</label>", home)


if __name__ == "__main__":
    unittest.main()
