"""How the web layer is put together: one route table with one permission
column, the time given to the handler, JSON replies through one helper, the
form read once into a ReportRequest, the platform asked in one place."""

import datetime
import http.client
import http.server
import io
import json
import subprocess
import sys
import threading
import unittest
import urllib.parse
from pathlib import Path
from unittest import mock

from spm_report import (
    auth,
    host,
    roles,
    ui_settings,
    web,
    web_dispatch,
    web_form,
    web_report,
    web_routes,
    web_server,
    web_state,
)
from spm_report.web_dbchoice import OperatorDb
from tests.web_support import F, Web, save_admin_limits

NOON = datetime.datetime(2026, 12, 1, 12, 0, 0)

ADMIN_ONLY_GET = {
    "/pictures": web_routes.NO_PICTURE_RIGHT,
    "/db": web_routes.NO_DB_RIGHT,
    "/admin": web_routes.NO_ACCOUNT_RIGHT,
}
ADMIN_ONLY_POST = {
    "/pictures/upload": web_routes.NO_PICTURE_RIGHT,
    "/db/test": web_routes.NO_DB_RIGHT,
    "/db/save": web_routes.NO_DB_RIGHT,
    "/admin/save": web_routes.NO_ACCOUNT_RIGHT,
    "/admin/delete": web_routes.NO_ACCOUNT_RIGHT,
    "/admin/adduser": web_routes.NO_ACCOUNT_RIGHT,
    "/admin/anything-else": web_routes.NO_ACCOUNT_RIGHT,
}


class LiveHandler(Web):
    """A real local server; who is signed in is set by the test."""

    def setUp(self):
        super().setUp()
        self.user = ("admin", "admin")
        outer = self
        for p in (
            mock.patch.object(web.Handler, "_user", lambda self: outer.user),
            mock.patch.object(auth, "needs_setup", lambda: False),
            mock.patch.object(web.Handler, "open_after", False),
        ):
            p.start()
            self.addCleanup(p.stop)
        self.httpd = http.server.ThreadingHTTPServer(
            ("127.0.0.1", 0), web.Handler
        )
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()
        self.addCleanup(self.httpd.server_close)
        self.addCleanup(self.httpd.shutdown)
        self.addCleanup(web_state.SUDO.clear)

    def ask(self, method, path, form=None):
        c = http.client.HTTPConnection(
            "127.0.0.1", self.httpd.server_address[1]
        )
        body = urllib.parse.urlencode(form or {}, doseq=True)
        c.request(
            method,
            path,
            body if method == "POST" else None,
            {"Content-Type": "application/x-www-form-urlencoded"},
        )
        r = c.getresponse()
        return r.status, dict(r.getheaders()), r.read().decode("utf-8")


class WhoMayAsk(LiveHandler):
    def test_an_operator_is_refused_every_admin_page_with_that_pages_own_text(
        self,
    ):
        self.user = ("op", "operator")
        for path, text in ADMIN_ONLY_GET.items():
            with self.subTest(get=path):
                status, _, body = self.ask("GET", path)
                self.assertEqual(status, 403)
                self.assertIn(text, body)
        for path, text in ADMIN_ONLY_POST.items():
            with self.subTest(post=path):
                status, _, body = self.ask("POST", path, {"name": "x"})
                self.assertEqual(status, 403)
                self.assertIn(text, body)

    def test_the_admin_may_open_the_admin_pages(self):
        for path in ADMIN_ONLY_GET:
            with self.subTest(get=path):
                self.assertEqual(self.ask("GET", path)[0], 200)

    def test_nobody_signed_in_is_sent_to_the_login_page(self):
        self.user = None
        for path in ("/", "/db", "/admin", "/pictures", "/picture"):
            with self.subTest(get=path):
                status, _, body = self.ask("GET", path)
                self.assertEqual(status, 200)
                self.assertIn("name=password", body)
        status, _, body = self.ask("POST", "/devices", {"db": "db1"})
        self.assertEqual(status, 401)
        self.assertIn("请先登录", body)

    def test_an_unknown_post_path_is_not_found(self):
        self.assertEqual(self.ask("POST", "/nothing-here")[0], 404)

    def test_the_routes_the_script_reads_as_json_are_marked_in_the_table(self):
        self.assertEqual(
            web_routes.JSON_ROUTES,
            {
                "/devices",
                "/estimate",
                "/preview",
                "/quick/save",
                "/quick/print",
                "/print",
                "/pickdir",
                "/open",
            },
        )

    def test_the_roles_are_spelled_once(self):
        self.assertTrue(roles.is_admin(("a", roles.ADMIN)))
        self.assertFalse(roles.is_admin(("o", roles.OPERATOR)))
        self.assertFalse(roles.is_admin(None))


class TheHandlerIsGivenTheTime(LiveHandler):
    def setUp(self):
        super().setUp()
        p = mock.patch.object(web.Handler, "clock", staticmethod(lambda: NOON))
        p.start()
        self.addCleanup(p.stop)

    def test_the_demo_report_is_named_by_the_handlers_time(self):
        status, headers, _ = self.ask("GET", "/demo")
        self.assertEqual(status, 302)
        self.assertIn(
            "20261201-120000", urllib.parse.unquote(headers["Location"])
        )

    def test_the_verified_state_of_an_admin_runs_from_the_handlers_time(self):
        with mock.patch.object(auth, "verify", lambda name, pw: "admin"):
            self.ask("POST", "/admin/save", {"name": "x", "confirm_pw": "p"})
        (until,) = web_state.SUDO.values()
        self.assertEqual(
            until, NOON + datetime.timedelta(seconds=web_state.SUDO_SECONDS)
        )

    def test_a_report_made_from_the_page_is_stamped_with_the_handlers_time(
        self,
    ):
        save_admin_limits()
        (self.tmp / "out").mkdir()
        status, _, body = self.ask(
            "POST",
            "/generate",
            {
                "db": "db1",
                "machine": "M-1",
                "item": "速度 RMS",
                "period": "latest",
                "fmt": "docx",
                "outdir": str(self.tmp / "out"),
            },
        )
        self.assertEqual(status, 200)
        self.assertIn("20261201", body)


class TheAdminsSettingsAreSavedByTheRoute(LiveHandler):
    def generate(self, title):
        (self.tmp / "out").mkdir(exist_ok=True)
        return self.ask(
            "POST",
            "/generate",
            {
                "db": "db1",
                "machine": "M-1",
                "item": "速度 RMS",
                "period": "latest",
                "fmt": "docx",
                "outdir": str(self.tmp / "out"),
                "title": title,
            },
        )

    def test_an_admins_title_is_saved_for_next_time_once_the_report_is_made(
        self,
    ):
        save_admin_limits()
        status, _, _ = self.generate("新表头")
        self.assertEqual(status, 200)
        self.assertEqual(ui_settings.load()["title"], "新表头")

    def test_printing_saves_an_admins_title_too(self):
        save_admin_limits()
        (self.tmp / "out").mkdir(exist_ok=True)
        with mock.patch.object(web.Handler, "print_after", False):
            status, _, _ = self.ask(
                "POST",
                "/print",
                {
                    "db": "db1",
                    "machine": "M-1",
                    "item": "速度 RMS",
                    "title": "打印表头",
                },
            )
        self.assertEqual(status, 200)
        self.assertEqual(ui_settings.load()["title"], "打印表头")

    def test_the_preview_saves_an_admins_title(self):
        save_admin_limits()
        status, _, _ = self.ask(
            "POST",
            "/preview",
            {
                "db": "db1",
                "machine": "M-1",
                "item": "速度 RMS",
                "title": "预览表头",
            },
        )
        self.assertEqual(status, 200)
        self.assertEqual(ui_settings.load()["title"], "预览表头")

    def test_a_request_that_fails_its_checks_saves_nothing(self):
        save_admin_limits()
        before = ui_settings.load()["title"]
        status, _, body = self.ask(
            "POST",
            "/generate",
            {"db": "db1", "item": "速度 RMS", "title": "不该保存"},
        )
        self.assertEqual(status, 200)
        self.assertIn("请至少选择一台设备和一个测量值", body)
        self.assertEqual(ui_settings.load()["title"], before)

    def test_an_operators_title_is_neither_printed_nor_saved(self):
        save_admin_limits()
        before = ui_settings.load()["title"]
        self.user = ("op", "operator")
        with mock.patch.object(
            web_dispatch, "operator_db", lambda: OperatorDb("db1", "")
        ):
            status, _, _ = self.generate("不该保存")
        self.assertEqual(status, 200)
        self.assertEqual(ui_settings.load()["title"], before)


class MakeReportTakesTheTime(Web):
    def test_the_file_name_comes_from_the_time_that_is_given(self):
        save_admin_limits()
        (self.tmp / "out").mkdir()
        form = F(period="latest", outdir=str(self.tmp / "out"))
        got, problem = web_report.make_report(
            ("admin", "admin"), web_form.read_request(form), NOON
        )
        self.assertEqual(problem, "")
        self.assertIn("20261201-120000", got[0].name)


class OneJsonHelper(LiveHandler):
    def test_the_device_list_reply_is_json_with_chinese_readable(self):
        status, headers, body = self.ask("POST", "/devices", {"db": "db1"})
        self.assertEqual(status, 200)
        self.assertEqual(
            headers["Content-Type"], "application/json; charset=utf-8"
        )
        self.assertIn("devices", json.loads(body))

    def test_the_preview_reply_is_json(self):
        save_admin_limits()
        status, headers, body = self.ask(
            "POST",
            "/preview",
            {
                "db": "db1",
                "machine": "M-1",
                "item": "速度 RMS",
                "period": "latest",
            },
        )
        self.assertEqual(
            headers["Content-Type"], "application/json; charset=utf-8"
        )
        self.assertIn("total", json.loads(body))


class TheFormIsReadOnce(Web):
    def test_selection_returns_one_named_request(self):
        save_admin_limits()
        request, problem = web_form.select(
            web_form.read_request(F(decimals="0"))
        )
        self.assertEqual(problem, "")
        self.assertIsInstance(request, web_form.Selection)
        self.assertEqual(
            (request.decimals, request.shows_every_reading, request.items),
            (0, False, ["速度 RMS"]),
        )
        self.assertEqual([m.no for m, _ in request.machines], ["M-1"])

    def test_its_page_counts_are_what_the_estimate_text_shows(self):
        save_admin_limits()
        request, _ = web_form.select(web_form.read_request(F()))
        total = sum(n for _, n in web_form.page_counts(request))
        self.assertIn(
            f"预计 {total} 页",
            web_form.estimate_text(web_form.read_request(F()))["text"],
        )


class OneWayToAskThePlatform(unittest.TestCase):
    def test_windows_and_mac_are_read_when_asked(self):
        for platform, windows, mac in (
            ("win32", True, False),
            ("darwin", False, True),
            ("linux", False, False),
        ):
            with self.subTest(platform=platform):
                with mock.patch.object(sys, "platform", platform):
                    self.assertEqual(host.is_windows(), windows)
                    self.assertEqual(host.is_mac(), mac)


class TheConsole(unittest.TestCase):
    def test_a_console_line_is_written_and_flushed_at_once(self):
        class Console(io.StringIO):
            flushed = 0

            def flush(self):
                self.flushed += 1

        out = Console()
        with mock.patch.object(sys, "stdout", out):
            web_server.say("打开浏览器")
        self.assertEqual(out.getvalue(), "打开浏览器\n")
        self.assertGreaterEqual(out.flushed, 1)

    def test_a_windowed_program_has_no_console_and_says_nothing(self):
        with mock.patch.object(sys, "stdout", None):
            web_server.say("hello")

    def test_say_does_not_use_print(self):
        with mock.patch("builtins.print", side_effect=AssertionError):
            web_server.say("hello")


class StartedAsAProgram(unittest.TestCase):
    def test_python_dash_m_spm_report_web_starts_the_program(self):
        got = subprocess.run(
            [sys.executable, "-B", "-m", "spm_report.web", "--help"],
            capture_output=True,
            text=True,
            cwd=Path(__file__).resolve().parents[1],
        )
        self.assertEqual(got.returncode, 0, got.stderr)
        self.assertIn("--no-browser", got.stdout)
