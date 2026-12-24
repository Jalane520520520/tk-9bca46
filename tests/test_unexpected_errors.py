"""Ticket 33: an error nobody planned for must give a readable Chinese message and a log entry, never a blank page."""

import http.client
import io
import json
import re
import sys
import tempfile
import threading
import unittest
import urllib.parse
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from spm_report import (
    auth,
    config,
    faultlog,
    quick,
    render_report,
    ui_settings,
    web,
    web_get,
    web_post_report,
    web_state,
)
from spm_report.sources.sql import DbError
from tests import real_export

SECRET = "Secret-Value-9137"
MESSAGE = "程序发生错误，本次操作未完成"
FORM = {
    "db": real_export.DATABASE,
    "machine": [real_export.MACHINE],
    "item": "速度 RMS",
    "period": "latest",
}


class Base(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        (self.dir / "out").mkdir()
        (self.dir / "settings.ini").write_text(
            "[数据源]\n类型 = csv\n输出文件夹 = %s\n" % (self.dir / "out"),
            encoding="utf-8",
        )
        for target, name, value in (
            (config, "ROOT", self.dir),
            (web, "ROOT", self.dir),
            (auth, "USERS_PATH", self.dir / "users.json"),
            (ui_settings, "PATH", self.dir / "ui_settings.json"),
            (quick, "PATH", self.dir / "quick_reports.json"),
            (quick, "LAST_PATH", self.dir / "last_selection.json"),
            (web.Handler, "log_folder", self.dir / "log"),
            (web.Handler, "open_after", False),
            (web.Handler, "print_after", False),
        ):
            patch = mock.patch.object(target, name, value, create=True)
            patch.start()
            self.addCleanup(patch.stop)
        auth.set_password("admin", "pw-123456", role="admin")
        self.httpd = web.serve("csv", port=0, open_browser=False)
        web_state.STATE["source"] = real_export.real_source(self.dir)
        self.port = self.httpd.server_address[1]
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()
        self.addCleanup(self.httpd.shutdown)
        self.ck = self.req(
            "POST", "/login", {"user": "admin", "password": "pw-123456"}
        )[1]

    def req(self, method, path, form=None, cookie="", headers=None):
        c = http.client.HTTPConnection("127.0.0.1", self.port)
        body = urllib.parse.urlencode(form or {}, doseq=True)
        h = {
            "Content-Type": "application/x-www-form-urlencoded",
            "Cookie": cookie,
        }
        h.update(headers or {})
        c.request(method, path, body if form is not None else None, h)
        r = c.getresponse()
        return (
            r.status,
            (r.getheader("Set-Cookie") or "").split(";")[0],
            r.read().decode("utf-8"),
        )

    def log(self):
        path = self.dir / "log" / "desktop.log"
        return path.read_text(encoding="utf-8") if path.exists() else ""

    def assertReadablePage(self, status, body):
        self.assertEqual(status, 500)
        self.assertIn(MESSAGE, body)
        self.assertIn("</html>", body)
        self.assertNotIn("Traceback", body)

    def assertLogged(self, route, kind):
        text = self.log()
        self.assertIn(route, text)
        self.assertIn("Traceback", text)
        self.assertIn(kind, text)
        self.assertNotIn(SECRET, text)


NUMBER = re.compile(r"错误编号：([0-9A-F]{6})")


class TheLogCannotBeWritten(Base):
    """Ticket 59 item 4: the error page shows a short number; the same number is in desktop.log, at once or at
    the next start when the log folder could not be written."""

    def setUp(self):
        super().setUp()
        self.second_place = self.dir / "second"
        patch = mock.patch.object(
            faultlog.tempfile, "gettempdir", return_value=str(self.second_place)
        )
        patch.start()
        self.addCleanup(patch.stop)
        memory = mock.patch.object(faultlog, "kept_in_memory", [])
        memory.start()
        self.addCleanup(memory.stop)

    def fail_once(self):
        with mock.patch.object(
            render_report,
            "build_report",
            side_effect=OSError(28, "No space left"),
        ):
            status, _, body = self.req("POST", "/generate", dict(FORM), self.ck)
        self.assertEqual(status, 500)
        found = NUMBER.search(body)
        self.assertTrue(found, body)
        return found.group(1), body

    def test_the_page_number_is_the_one_in_the_log(self):
        number, body = self.fail_once()
        self.assertIn(f"fault {number} POST /generate", self.log())
        self.assertIn(MESSAGE, body)

    def test_a_json_reply_carries_the_number_too(self):
        with mock.patch.object(
            web_post_report, "preview_data", side_effect=KeyError("x")
        ):
            _, _, body = self.req("POST", "/preview", dict(FORM), self.ck)
        number = NUMBER.search(json.loads(body)["text"]).group(1)
        self.assertIn(f"fault {number} POST /preview", self.log())

    def test_a_log_folder_that_cannot_be_written_is_told_at_the_next_start(
        self,
    ):
        (self.dir / "log").write_text(
            "a file where the folder should be", "utf-8"
        )
        number, _ = self.fail_once()
        kept = list(self.second_place.rglob("*"))
        self.assertTrue(
            any(number in p.read_text("utf-8") for p in kept if p.is_file())
        )
        (
            self.dir / "log"
        ).unlink()  # the next start: the folder can be made again
        faultlog.append_log(self.dir / "log", "window_start")
        text = self.log()
        self.assertIn(f"fault {number} POST /generate", text)
        self.assertLess(text.index(number), text.index("window_start"))
        self.assertFalse(any(p.is_file() for p in self.second_place.rglob("*")))
        faultlog.append_log(self.dir / "log", "window_start")
        self.assertEqual(
            self.log().count(number), 1
        )  # moved once, not copied again

    def test_when_the_second_place_cannot_be_written_either_it_is_kept_in_memory(
        self,
    ):
        (self.dir / "log").write_text("blocked", "utf-8")
        self.second_place.write_text("blocked too", "utf-8")
        number, _ = self.fail_once()
        (self.dir / "log").unlink()
        faultlog.append_log(self.dir / "log", "window_start")
        self.assertIn(f"fault {number} POST /generate", self.log())


class DamagedSettingsFiles(Base):
    """Since ticket 50 these are planned for: the page opens and names the file kept as .bad."""

    def assertOpensAndNames(self, status, body, name):
        self.assertEqual(status, 200)
        self.assertIn(f"{name}.bad", body)
        self.assertNotIn("Traceback", body)
        self.assertTrue((self.dir / f"{name}.bad").exists())

    def test_damaged_ui_settings_at_login(self):
        (self.dir / "ui_settings.json").write_text(
            '{"title": "报告", "thresholds": {', encoding="utf-8"
        )
        status, _, body = self.req(
            "POST", "/login", {"user": "admin", "password": "pw-123456"}
        )
        self.assertIn(status, (200, 302, 303))
        status, _, body = self.req("GET", "/", cookie=self.ck)
        self.assertOpensAndNames(status, body, "ui_settings.json")

    def test_ui_settings_with_a_bom_is_read_on_the_main_page(self):
        (self.dir / "ui_settings.json").write_text("\ufeff{}", encoding="utf-8")
        status, _, body = self.req("GET", "/", cookie=self.ck)
        self.assertEqual(status, 200)
        self.assertNotIn("ui_settings.json.bad", body)

    def test_report_ini_saved_in_gbk(self):
        (self.dir / "report.ini").write_bytes(
            "[报告]\n标题 = 振动测量报告\n".encode("gbk")
        )
        status, _, body = self.req("GET", "/", cookie=self.ck)
        self.assertOpensAndNames(status, body, "report.ini")


class FailuresWhileMakingAReport(Base):
    def test_full_disk_during_generate(self):
        with mock.patch.object(
            render_report,
            "build_report",
            side_effect=OSError(28, "No space left on device"),
        ):
            status, _, body = self.req(
                "POST", "/generate", dict(FORM, note=SECRET), self.ck
            )
        self.assertReadablePage(status, body)
        self.assertLogged("POST /generate", "OSError")

    def test_missing_chinese_fonts_for_the_pdf(self):
        with mock.patch(
            "spm_report.render_pdf.register_font",
            side_effect=RuntimeError("找不到可用的中文字体"),
        ):
            status, _, body = self.req(
                "POST", "/generate", dict(FORM, fmt="pdf"), self.ck
            )
        self.assertReadablePage(status, body)
        self.assertLogged("POST /generate", "RuntimeError")

    def test_unexpected_error_in_a_json_route_is_a_json_reply(self):
        with mock.patch.object(
            web_post_report, "preview_data", side_effect=KeyError(SECRET)
        ):
            status, _, body = self.req(
                "POST", "/preview", dict(FORM, note=SECRET), self.ck
            )
        data = json.loads(body)
        self.assertEqual(status, 200)
        self.assertIs(data["ok"], False)
        self.assertIn(MESSAGE, data["text"])
        self.assertTrue(data["warn"])
        self.assertIn(MESSAGE, data["html"])
        self.assertEqual(data["per"], {})
        self.assertNotIn(SECRET, body)
        self.assertLogged("POST /preview", "KeyError")

    def test_json_route_asked_by_the_page_with_x_inline(self):
        with mock.patch(
            "spm_report.web_post_admin.machine_db",
            side_effect=ValueError("boom"),
        ):
            status, _, body = self.req(
                "POST",
                "/pictures/upload",
                {"machine": real_export.MACHINE},
                self.ck,
                {"X-Inline": "1"},
            )
        self.assertEqual(json.loads(body)["ok"], False)
        self.assertIn(MESSAGE, json.loads(body)["text"])


class WhatStaysTheSame(Base):
    def test_permission_error_keeps_its_own_message(self):
        with mock.patch.object(
            render_report, "build_report", side_effect=PermissionError("locked")
        ):
            status, _, body = self.req("POST", "/generate", FORM, self.ck)
        self.assertEqual(status, 200)
        self.assertIn("同名文件已打开", body)
        self.assertEqual(self.log(), "")

    def test_db_error_keeps_its_own_page(self):
        with mock.patch.object(
            web_get, "main_page", side_effect=DbError("连不上主机")
        ):
            status, _, body = self.req("GET", "/", cookie=self.ck)
        self.assertEqual(status, 503)
        self.assertIn("无法连接到数据库", body)
        self.assertEqual(self.log(), "")

    def test_a_closed_browser_connection_is_not_an_app_fault(self):
        for error in (
            BrokenPipeError(),
            ConnectionResetError(),
            ConnectionAbortedError(),
        ):
            with mock.patch.object(web_get, "main_page", side_effect=error):
                try:
                    self.req("GET", "/", cookie=self.ck)
                except (http.client.HTTPException, OSError):
                    pass
        self.assertEqual(self.log(), "")
        self.assertEqual(
            self.req("GET", "/ping")[0], 200
        )  # the server is still answering


class RouteAndPasswordsInTheLog(Base):
    def test_log_has_time_route_and_no_secrets(self):
        message = (
            "ODBC failed: DRIVER={x};SERVER=h;UID=sa;PWD=%s;Trusted=no" % SECRET
        )
        with mock.patch.object(
            web_post_report, "estimate_text", side_effect=RuntimeError(message)
        ):
            status, _, body = self.req(
                "POST",
                "/estimate?token=%s" % SECRET,
                dict(FORM, password=SECRET),
                self.ck,
            )
        self.assertIs(json.loads(body)["ok"], False)
        text = self.log()
        self.assertRegex(text, r"^\d{4}-\d\d-\d\d \d\d:\d\d:\d\d")
        self.assertIn("POST /estimate", text)
        self.assertIn("RuntimeError", text)
        self.assertNotIn(SECRET, text)
        self.assertNotIn("PWD", text)
        self.assertNotIn(self.ck.split("=", 1)[1], text)
        self.assertNotIn(SECRET, body)


class ReplyAlreadyStarted(unittest.TestCase):
    def test_no_second_reply_is_sent(self):
        folder = Path(tempfile.mkdtemp())
        h = web.Handler.__new__(web.Handler)
        h.command, h.path, h.headers = "GET", "/download?f=x", {}
        h.request_version, h.requestline, h.client_address = (
            "HTTP/1.0",
            "GET /download HTTP/1.0",
            ("127.0.0.1", 1),
        )
        h.wfile = io.BytesIO()
        h.log_folder = folder

        def half_sent():
            h.send_response(200)
            h.end_headers()
            h.wfile.write(b"part")
            raise ValueError("died half way")

        with mock.patch.object(web_state, "STATE", {}):
            h.guard(half_sent)
        sent = h.wfile.getvalue()
        self.assertEqual(sent.count(b"HTTP/1.0 "), 1)
        self.assertNotIn(MESSAGE.encode(), sent)
        self.assertIn(
            "ValueError", (folder / "desktop.log").read_text(encoding="utf-8")
        )

    def test_a_reply_that_was_only_queued_is_replaced_not_doubled(self):
        h = web.Handler.__new__(web.Handler)
        h.command, h.path, h.headers = "GET", "/download?f=x", {}
        h.request_version, h.requestline, h.client_address = (
            "HTTP/1.0",
            "GET /download HTTP/1.0",
            ("127.0.0.1", 1),
        )
        h.wfile = io.BytesIO()
        h.log_folder = Path(tempfile.mkdtemp())

        def died_before_the_headers_were_sent():
            h.send_response(
                200
            )  # queued, not sent: end_headers() was never reached
            raise ValueError("died early")

        with mock.patch.object(web_state, "STATE", {}):
            h.guard(died_before_the_headers_were_sent)
        sent = h.wfile.getvalue()
        self.assertEqual(sent.count(b"HTTP/1.0 "), 1)
        self.assertIn(b"HTTP/1.0 500", sent)
        self.assertIn(MESSAGE.encode(), sent)


if __name__ == "__main__":
    unittest.main()
