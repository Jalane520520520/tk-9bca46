import http.client
import http.server
import io
import sys
import tempfile
import threading
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from spm_report import auth, cli, license, web
from spm_report.config import Settings


class BadFormBody(unittest.TestCase):
    def setUp(self):
        outer = self
        self.user = ("admin", "admin")
        for p in (
            mock.patch.object(web.Handler, "_user", lambda self: outer.user),
            mock.patch.object(auth, "needs_setup", lambda: False),
        ):
            p.start()
            self.addCleanup(p.stop)
        self.httpd = http.server.ThreadingHTTPServer(
            ("127.0.0.1", 0), web.Handler
        )
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()
        self.addCleanup(self.httpd.server_close)
        self.addCleanup(self.httpd.shutdown)

    def post(self, path, body):
        c = http.client.HTTPConnection(
            "127.0.0.1", self.httpd.server_address[1], timeout=5
        )
        c.request(
            "POST",
            path,
            body,
            {"Content-Type": "application/x-www-form-urlencoded"},
        )
        r = c.getresponse()
        return r.status, r.read().decode("utf-8")

    def test_a_form_body_that_is_not_utf8_gets_a_400_reply(self):
        for path in ("/generate", "/login", "/estimate"):
            with self.subTest(path):
                status, text = self.post(path, b"fname=\xff\xfe&db=x")
                self.assertEqual(status, 400)
                self.assertIn("无法识别", text)

    def test_a_normal_body_is_still_read(self):
        status, _ = self.post(
            "/login", "user=nobody&password=wrong-pass".encode("utf-8")
        )
        self.assertEqual(status, 401)


class CheckWithoutSupport(unittest.TestCase):
    def test_check_on_a_source_that_cannot_check_says_so(self):
        class Plain:
            closed = False

            def close(self):
                self.closed = True

        src = Plain()
        err = io.StringIO()
        with (
            mock.patch.object(cli, "make_source", lambda s, name: src),
            mock.patch.object(cli, "load_settings", lambda: Settings()),
            redirect_stderr(err),
            redirect_stdout(io.StringIO()),
        ):
            with self.assertRaises(SystemExit) as cm:
                cli.main(["--check"])
        self.assertNotEqual(cm.exception.code, 0)
        self.assertIn("--check", err.getvalue())
        self.assertIn("SQL", err.getvalue())
        self.assertTrue(src.closed)

    def test_check_on_the_sql_source_still_prints_its_lines(self):
        class Sql:
            def check(self, database):
                return [f"ok {database}"]

            def close(self):
                pass

        out = io.StringIO()
        with (
            mock.patch.object(cli, "make_source", lambda s, name: Sql()),
            mock.patch.object(cli, "load_settings", lambda: Settings()),
            redirect_stdout(out),
        ):
            self.assertEqual(cli.main(["--check", "--database", "D1"]), 0)
        self.assertEqual(out.getvalue().strip(), "ok D1")


class NotifyAnswer(unittest.TestCase):
    def test_notify_says_false_when_the_window_cannot_open(self):
        folder = Path(tempfile.mkdtemp())
        with (
            mock.patch.dict("os.environ", {"SPM_NO_GUI": ""}),
            mock.patch.dict(sys.modules, {"tkinter": None}),
            mock.patch("builtins.input", return_value=""),
            redirect_stdout(io.StringIO()),
        ):
            got = license.notify("需要证书", folder)
        self.assertIs(got, False)
        self.assertTrue((folder / "弹窗错误.txt").exists())

    def test_notify_without_a_screen_is_false(self):
        with mock.patch.dict("os.environ", {"SPM_NO_GUI": "1"}):
            self.assertIs(license.notify("x"), False)


if __name__ == "__main__":
    unittest.main()
