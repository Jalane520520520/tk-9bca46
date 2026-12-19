import contextlib
import datetime
import email.message
import http.client
import http.server
import io
import json
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import os
import sys
import urllib.request
import webbrowser

from spm_report import (
    auth,
    render_report,
    web,
    web_post_report,
    web_report,
    web_state,
)
from spm_report.config import Settings
from tests.web_support import Web


class Threads(unittest.TestCase):
    def spy(self):
        made = []
        real = threading.Thread

        class Spy(real):
            def __init__(self, *a, **kw):
                super().__init__(*a, **kw)
                made.append(self)

        return Spy, made

    def test_opening_a_file_on_windows_never_keeps_the_program_alive(self):
        Spy, made = self.spy()
        with (
            mock.patch.object(sys, "platform", "win32"),
            mock.patch.object(web_report, "_startfile", lambda p: None),
            mock.patch.object(threading, "Thread", Spy),
        ):
            web_report.open_file("a.docx")
        made[0].join()
        self.assertTrue(made[0].daemon)

    def test_printing_on_windows_never_keeps_the_program_alive(self):
        Spy, made = self.spy()
        with (
            mock.patch.object(sys, "platform", "win32"),
            mock.patch.object(os, "startfile", lambda p, v: None, create=True),
            mock.patch.object(threading, "Thread", Spy),
        ):
            web_post_report.print_file("a.docx")
        self.assertTrue(made[0].daemon)


class Handlers(Web):
    """Handler 的几个小方法，不开网络。"""

    def handler(self, headers=None):
        h = object.__new__(web.Handler)
        h.sent = []
        h.send_response = lambda code, *a: h.sent.append(("status", code))
        h.send_header = lambda k, v: h.sent.append((k, v))
        h.end_headers = lambda: h.sent.append("end")
        h.wfile = io.BytesIO()
        h.headers = email.message.Message()
        for k, v in (headers or {}).items():
            h.headers[k] = v
        h.command = "GET"
        h.path = "/"
        return h

    def test_json_replies_are_utf8_with_chinese_kept_readable(self):
        h = self.handler()
        h._json({"text": "没连上"})
        self.assertEqual(
            h.wfile.getvalue(), '{"text": "没连上"}'.encode("utf-8")
        )
        self.assertEqual(
            h.sent,
            [
                ("status", 200),
                ("Content-Type", "application/json; charset=utf-8"),
                "end",
            ],
        )

    def test_the_inline_picture_reply_is_a_short_json_with_the_result(self):
        def reply(**kw):
            h = self.handler({"X-Inline": "1"})
            h._pic_reply(("a", "admin"), **kw)
            return h, json.loads(h.wfile.getvalue())

        h, got = reply()
        self.assertEqual(got, {"ok": True, "text": "", "show": False})
        self.assertIn(
            ("Content-Type", "application/json; charset=utf-8"), h.sent
        )
        self.assertEqual(
            reply(msg="已上传 <1>", show=True)[1],
            {"ok": True, "text": "已上传 <1>", "show": True},
        )
        self.assertEqual(
            reply(msg="好", error="太大了")[1],
            {"ok": False, "text": "太大了", "show": False},
        )

    def test_the_inline_picture_reply_keeps_chinese_readable_like_every_json_reply(
        self,
    ):
        h = self.handler({"X-Inline": "1"})
        h._pic_reply(("a", "admin"), msg="已上传")
        self.assertIn("已上传".encode("utf-8"), h.wfile.getvalue())

    def test_without_the_inline_mark_the_whole_picture_page_comes_back(self):
        h = self.handler()
        out = []
        h._send = lambda body, *a, **kw: out.append(body)
        h._pic_reply(("a", "admin"), msg="已上传")
        self.assertIn("<h2>每台设备一张测点图</h2>", out[0].decode("utf-8"))
        self.assertIn("已上传", out[0].decode("utf-8"))

    def test_the_verified_state_ends_exactly_at_its_time(self):
        h = self.handler()
        h._tok = lambda: "tok"
        t = datetime.datetime(2026, 11, 1, 12, 0, 0)

        self.addCleanup(web_state.SUDO.clear)
        h.clock = lambda: t  # the handler is given the time, it never reads it
        web_state.SUDO["tok"] = t
        self.assertFalse(h._sudo())
        web_state.SUDO["tok"] = t + datetime.timedelta(seconds=1)
        self.assertTrue(h._sudo())
        web_state.SUDO["tok"] = t - datetime.timedelta(seconds=1)
        self.assertFalse(h._sudo())
        del web_state.SUDO["tok"]
        self.assertFalse(h._sudo())


class Routes(Web):
    """真的开一个本地服务，直接请求几个页面（账号用假的）。"""

    def setUp(self):
        super().setUp()
        self.user = ("admin", "admin")
        outer = self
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
        self.addCleanup(web_state.SUDO.clear)

    def get(self, path, cookie=""):
        c = http.client.HTTPConnection(
            "127.0.0.1", self.httpd.server_address[1]
        )
        c.request("GET", path, headers={"Cookie": cookie} if cookie else {})
        r = c.getresponse()
        return r.status, dict(r.getheaders()), r.read()

    def test_leaving_ends_the_verified_state_of_that_login(self):
        web_state.SUDO["abc"] = datetime.datetime.now() + datetime.timedelta(
            hours=1
        )
        web_state.SUDO["other"] = datetime.datetime.now() + datetime.timedelta(
            hours=1
        )
        status, headers, body = self.get("/logout", "s=abc")
        self.assertEqual(status, 200)
        self.assertNotIn("abc", web_state.SUDO)
        self.assertIn("other", web_state.SUDO)
        self.assertEqual(headers["Set-Cookie"], "s=; Max-Age=0; Path=/")

    def test_a_made_report_downloads_with_its_name_and_type(self):
        for name, kind in (
            (
                "报告 1.docx",
                "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            ),
            ("报告.PDF", "application/pdf"),
        ):
            f = self.tmp / name
            f.write_bytes(b"FILE-" + name.encode("utf-8"))
            web_state.STATE["made"] = {name: f}
            status, headers, body = self.get(
                "/download?f=" + urllib.parse.quote(name)
            )
            self.assertEqual(status, 200)
            self.assertEqual(headers["Content-Type"], kind)
            self.assertEqual(
                headers["Content-Disposition"],
                "attachment; filename*=UTF-8''" + urllib.parse.quote(name),
            )
            self.assertEqual(body, b"FILE-" + name.encode("utf-8"))

    def test_a_file_that_was_not_made_is_not_found(self):
        status, headers, body = self.get("/download?f=x.docx")
        self.assertEqual(status, 404)
        self.assertIn("找不到文件", body.decode("utf-8"))
        self.assertEqual(self.get("/download")[0], 404)

    def test_two_reports_with_one_file_name_each_keep_their_own_link(self):
        def fake(devices, cfg, out, **kw):
            Path(out).write_bytes(b"IN-" + Path(out).parent.name.encode())

        links = []
        with mock.patch.object(render_report, "build_report", fake):
            for folder in ("a", "b"):
                (self.tmp / folder).mkdir()
                c = http.client.HTTPConnection(
                    "127.0.0.1", self.httpd.server_address[1]
                )
                c.request(
                    "POST",
                    "/generate",
                    urllib.parse.urlencode(
                        {
                            "db": "db1",
                            "machine": "M-1",
                            "item": "速度 RMS",
                            "fname": "日报",
                            "outdir": str(self.tmp / folder),
                        }
                    ),
                    {"Content-Type": "application/x-www-form-urlencoded"},
                )
                page = c.getresponse().read().decode("utf-8")
                links.append(page.split("<a download href='")[1].split("'")[0])
        for link, folder in zip(links, ("a", "b")):
            status, headers, body = self.get(link)
            self.assertEqual(
                (status, body), (200, b"IN-" + folder.encode()), link
            )
            self.assertIn(
                urllib.parse.quote("日报.docx"),
                headers["Content-Disposition"],
            )
        self.assertEqual(
            self.get("/download?f=" + urllib.parse.quote("日报_9.docx"))[0],
            404,
        )

    def test_a_picture_is_sent_with_the_type_of_its_file(self):
        for ext, kind in (
            (".png", "image/png"),
            (".jpg", "image/jpeg"),
            (".jpeg", "image/jpeg"),
            (".bmp", "image/bmp"),
            (".gif", "image/gif"),
        ):
            for old in (self.tmp / "pics").glob("M-1.*"):
                old.unlink()
            (self.tmp / "pics" / ("M-1" + ext)).write_bytes(
                b"PIC" + ext.encode()
            )
            status, headers, body = self.get("/picture?m=M-1&db=db1")
            self.assertEqual(
                (
                    status,
                    headers["Content-Type"],
                    headers["Cache-Control"],
                    body,
                ),
                (200, kind, "no-store", b"PIC" + ext.encode()),
            )

    def test_a_picture_is_looked_for_in_the_database_named_in_the_address_first(
        self,
    ):
        (self.tmp / "pics" / "M-9.png").write_bytes(b"x")
        self.assertEqual(self.get("/picture?m=M-9&db=db2")[0], 200)
        self.assertEqual(self.src.asked, ["db2"])

    def test_a_missing_picture_or_machine_is_not_found(self):
        self.assertEqual(self.get("/picture?m=M-1&db=db1")[0], 404)
        self.assertIn(
            "没有这张图", self.get("/picture?m=NOPE")[2].decode("utf-8")
        )

    def test_only_the_administrator_may_open_the_admin_pages(self):
        self.user = ("op", "operator")
        for path, text in (
            ("/pictures", "仅管理员可更换测点图。<a href=/>返回</a>"),
            ("/db", "仅管理员可修改数据库连接。<a href=/>返回</a>"),
            ("/admin", "仅管理员可管理账号。<a href=/>返回</a>"),
        ):
            status, headers, body = self.get(path)
            self.assertEqual(status, 403, path)
            self.assertIn(text, body.decode("utf-8"))

    def test_the_demo_report_is_made_and_the_browser_is_sent_to_its_download(
        self,
    ):
        import spm_report.demo as demo

        def fake(out, now):
            Path(out).write_bytes(b"d")

        web_state.STATE["settings"].output_dir.mkdir(
            parents=True, exist_ok=True
        )
        with mock.patch.object(demo, "build_demo", fake):
            c = http.client.HTTPConnection(
                "127.0.0.1", self.httpd.server_address[1]
            )
            c.request("GET", "/demo")
            r = c.getresponse()
            r.read()
        self.assertEqual(r.status, 302)
        loc = r.getheader("Location")
        self.assertRegex(
            urllib.parse.unquote(loc),
            r"^/download\?f=演示报告_测试文字行_\d{8}-\d{6}\.docx$",
        )


class Startup(unittest.TestCase):
    real_serve = staticmethod(web.serve)

    def setUp(self):
        self.calls = []
        self.httpd = mock.Mock()
        self.opened = []
        for p in (
            mock.patch.object(web, "safe_console", lambda: None),
            mock.patch.object(web, "running_url", lambda: None),
            mock.patch.object(web, "serve", self.fake_serve),
            mock.patch.object(
                webbrowser, "open", lambda url: self.opened.append(url)
            ),
        ):
            p.start()
            self.addCleanup(p.stop)

    def fake_serve(self, *a):
        self.calls.append(a)
        return self.httpd

    def test_the_defaults_are_the_standard_port_and_a_browser(self):
        web.main([])
        self.assertEqual(self.calls, [("", 8765, True)])
        self.httpd.serve_forever.assert_called_once_with()

    def test_the_command_line_choices_are_passed_on(self):
        web.main(["--source", "mock", "--port", "9000", "--no-browser"])
        self.assertEqual(self.calls, [("mock", 9000, False)])

    def test_pressing_ctrl_c_ends_quietly(self):
        self.httpd.serve_forever.side_effect = KeyboardInterrupt
        web.main([])

    def test_an_already_running_program_is_opened_instead_of_starting_another(
        self,
    ):
        out = io.StringIO()
        with (
            mock.patch.object(
                web, "running_url", lambda: "http://127.0.0.1:1234/"
            ),
            contextlib.redirect_stdout(out),
        ):
            web.main([])
            web.main(["--no-browser"])
        self.assertEqual(
            out.getvalue(), "已经在运行，打开：http://127.0.0.1:1234/\n" * 2
        )
        self.assertEqual(self.opened, ["http://127.0.0.1:1234/"])
        self.assertEqual(self.calls, [])

    def test_the_already_running_notice_is_flushed_at_once_so_the_launcher_window_shows_it(
        self,
    ):
        prints = []
        with (
            mock.patch.object(
                web, "running_url", lambda: "http://127.0.0.1:1234/"
            ),
            mock.patch.object(web, "say", prints.append),
        ):
            web.main(["--no-browser"])
        self.assertEqual(
            prints,
            ["已经在运行，打开：http://127.0.0.1:1234/"],
        )

    def test_a_missing_licence_shows_the_reason_and_starts_again_once_it_is_fixed(
        self,
    ):
        from spm_report import license as lic

        asked = []
        first = []

        def serve(*a):
            self.calls.append(a)
            if not first:
                first.append(1)
                raise web.NoLicense("没有授权")
            return self.httpd

        with (
            mock.patch.object(web, "serve", serve),
            mock.patch.object(
                lic, "notify", lambda why: asked.append(why) or True
            ),
        ):
            web.main(["--source", "mock", "--port", "9001"])
        self.assertEqual(asked, ["没有授权"])
        self.assertEqual(self.calls, [("mock", 9001, True)] * 2)

    def test_a_missing_licence_that_is_not_fixed_ends_the_program(self):
        from spm_report import license as lic

        def serve(*a):
            raise web.NoLicense("没有授权")

        with (
            mock.patch.object(web, "serve", serve),
            mock.patch.object(lic, "notify", lambda why: False),
        ):
            with self.assertRaises(web.NoLicense):
                web.main([])

    def test_serve_uses_the_standard_port_when_none_is_given(self):
        from spm_report import license as lic

        seen = []

        class FakeServer:
            def __init__(self, addr, handler):
                seen.append(addr)
                self.server_address = addr

        tmp = Path(tempfile.mkdtemp())
        settings = Settings(output_dir=tmp / "out")
        with (
            mock.patch.object(lic, "check", lambda: (True, "ok")),
            mock.patch.object(web, "load_settings", lambda: settings),
            mock.patch.object(web, "make_source", lambda s, k: object()),
            mock.patch.object(auth, "needs_setup", lambda: False),
            mock.patch.object(web, "ThreadingHTTPServer", FakeServer),
            mock.patch.object(web, "ROOT", tmp),
            mock.patch.object(web, "launcher_dirs", lambda: []),
        ):
            self.real_serve(open_browser=False)
        self.assertEqual(seen, [("127.0.0.1", 8765)])
        self.assertEqual((tmp / web.PORT_FILE).read_text("utf-8"), "8765")

    def test_serve_keeps_the_settings_and_source_and_opens_the_browser_half_a_second_later(
        self,
    ):
        from spm_report import license as lic

        timers = []

        class FakeServer:
            def __init__(self, addr, handler):
                self.server_address = addr

        class FakeTimer:
            def __init__(self, delay, fn):
                timers.append((delay, fn))

            def start(self):
                timers.append("started")

        tmp = Path(tempfile.mkdtemp())
        settings = Settings(output_dir=tmp / "out")
        source = object()
        with (
            mock.patch.object(lic, "check", lambda: (True, "ok")),
            mock.patch.object(web, "load_settings", lambda: settings),
            mock.patch.object(web, "make_source", lambda s, k: source),
            mock.patch.object(auth, "needs_setup", lambda: False),
            mock.patch.object(web, "ThreadingHTTPServer", FakeServer),
            mock.patch.object(web, "ROOT", tmp),
            mock.patch.object(web, "launcher_dirs", lambda: []),
            mock.patch.object(threading, "Timer", FakeTimer),
        ):
            self.real_serve("", 9123, True)
            self.assertIs(web_state.STATE["settings"], settings)
            self.assertIs(web_state.STATE["source"], source)
        self.assertTrue((tmp / "out").is_dir())
        self.assertEqual(timers[1], "started")
        self.assertEqual(timers[0][0], 0.5)
        timers[0][1]()
        self.assertEqual(self.opened, ["http://127.0.0.1:9123/"])


if __name__ == "__main__":
    unittest.main()
