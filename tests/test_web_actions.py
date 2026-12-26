import datetime
import http.server
import sys
import tempfile
import threading
import types
import unittest
from pathlib import Path, PureWindowsPath
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import os
import subprocess
import sys

from spm_report import (
    auth,
    output,
    render_report,
    ui_settings,
    web,
    web_post_report,
    web_report,
    web_server,
    web_state,
)
from spm_report.web_report import Made
from tests.real_export import MACHINE
from tests.real_web import SECOND_MACHINE, RealWeb
from tests.real_web import real_form as F
from tests.web_support import D, make_report, save_admin_limits


class Trial(unittest.TestCase):
    def test_a_trial_account_is_one_with_time_left(self):
        with (
            mock.patch.object(auth, "load", lambda: {"users": {"t": {"x": 1}}}),
            mock.patch.object(
                auth,
                "trial_left",
                lambda u: (
                    datetime.timedelta(hours=1) if u == {"x": 1} else None
                ),
            ),
        ):
            self.assertTrue(web_state.is_trial(("t", "operator")))
            self.assertFalse(web_state.is_trial(("other", "operator")))
        with (
            mock.patch.object(auth, "load", lambda: {"users": {"t": {}}}),
            mock.patch.object(auth, "trial_left", lambda u: None),
        ):
            self.assertFalse(web_state.is_trial(("t", "admin")))

    def test_no_user_is_not_a_trial(self):
        self.assertFalse(web_state.is_trial(None))
        self.assertFalse(web_state.is_trial(()))


class MakeReport(RealWeb):
    USER = ("admin", "admin")

    def setUp(self):
        super().setUp()
        self.calls = []

        def fake(devices, cfg, out, options, now):
            self.calls.append((devices, out, dict(vars(options), now=now)))
            Path(out).write_bytes(b"x")

        p = mock.patch.object(render_report, "build_report", fake)
        p.start()
        self.addCleanup(p.stop)
        t = mock.patch.object(
            web_state, "is_trial", lambda user: user[0] == "trial"
        )
        t.start()
        self.addCleanup(t.stop)

    def test_a_problem_in_the_selection_is_passed_on(self):
        self.assertEqual(
            make_report(self.USER, F(db="")), (None, "请先选择数据库")
        )
        self.assertEqual(self.calls, [])

    def test_the_default_folder_and_a_dated_name(self):
        (self.tmp / "out").mkdir()
        got, problem = make_report(self.USER, F())
        self.assertEqual(problem, "")
        path, n, pages, decimals, key = got
        self.assertEqual(path.parent, self.tmp / "out")
        self.assertRegex(path.name, r"^报告_\d{8}-\d{6}\.docx$")
        self.assertEqual((n, pages, decimals), (1, 1, 2))
        self.assertTrue(path.exists())
        self.assertEqual(key, path.name)
        self.assertEqual(web_state.STATE["made"][key], Made(path, "admin"))

    def test_the_chosen_folder_and_file_name(self):
        got, _ = make_report(
            self.USER, F(outdir=str(self.tmp), fname="我的报告")
        )
        self.assertEqual(got[0], self.tmp / "我的报告.docx")
        again, _ = make_report(
            self.USER, F(outdir=str(self.tmp), fname="我的报告")
        )
        self.assertEqual(again[0], self.tmp / "我的报告_2.docx")
        self.assertTrue(got[0].exists())

    def test_a_folder_that_does_not_exist_is_an_error(self):
        got, problem = make_report(self.USER, F(outdir=str(self.tmp / "没有")))
        self.assertIsNone(got)
        self.assertEqual(
            problem, f"保存位置「{self.tmp / '没有'}」不存在，请重新选择文件夹"
        )
        self.assertEqual(self.calls, [])

    def test_the_pdf_choice_makes_a_pdf_with_the_pdf_builder(self):
        import spm_report.render_pdf as rp

        seen = []

        def fake_pdf(devices, cfg, out, **kw):
            seen.append(out)
            Path(out).write_bytes(b"x")

        with mock.patch.object(rp, "build_pdf", fake_pdf):
            got, _ = make_report(
                self.USER, F(outdir=str(self.tmp), fname="a", fmt="pdf")
            )
        self.assertEqual(got[0], self.tmp / "a.pdf")
        self.assertEqual(seen, [self.tmp / "a.pdf"])
        self.assertEqual(self.calls, [])

    def test_what_the_builder_is_told(self):
        save_admin_limits()
        make_report(
            self.USER,
            F(
                outdir=str(self.tmp),
                fname="a",
                decimals="0",
                date_from="2026/11/01",
            ),
        )
        devices, out, kw = self.calls[0]
        self.assertEqual([m.no for m, _ in devices], [MACHINE])
        self.assertEqual(kw["items"], ["速度 RMS"])
        self.assertEqual(
            (kw["decimals"], kw["shows_every_reading"], kw["trial"]),
            (0, True, False),
        )
        self.assertIsInstance(kw["now"], D)
        self.assertEqual(kw["title"], ui_settings.load()["title"])
        self.assertEqual(kw["thresholds"](MACHINE)["速度 RMS"]["停机"], 7.2)

    def test_a_fresh_install_tells_the_builder_no_alarm_values(self):
        make_report(self.USER, F(outdir=str(self.tmp), fname="a"))
        _devices, _out, kw = self.calls[0]
        self.assertEqual(kw["thresholds"](MACHINE)["速度 RMS"], {})

    def test_a_trial_account_gets_the_trial_mark(self):
        make_report(("trial", "operator"), F(outdir=str(self.tmp), fname="a"))
        self.assertTrue(self.calls[0][2]["trial"])

    def test_demo_data_is_marked_in_the_title(self):
        self.src.is_mock = True
        make_report(self.USER, F(outdir=str(self.tmp), fname="a", title="表头"))
        self.assertEqual(self.calls[0][2]["title"], "【演示数据】表头")

    def test_a_title_in_the_form_is_saved_for_next_time(self):
        make_report(
            self.USER, F(outdir=str(self.tmp), fname="a", title="新表头")
        )
        self.assertEqual(ui_settings.load()["title"], "新表头")
        make_report(self.USER, F(outdir=str(self.tmp), fname="b"))
        self.assertEqual(self.calls[1][2]["title"], "新表头")

    def test_an_open_file_or_a_locked_folder_gives_a_clear_message(self):
        def deny(*a, **k):
            raise PermissionError("x")

        with mock.patch.object(render_report, "build_report", deny):
            got, problem = make_report(
                self.USER, F(outdir=str(self.tmp), fname="a")
            )
        self.assertIsNone(got)
        self.assertEqual(
            problem,
            f"无法保存到「{self.tmp}」：同名文件已打开，或文件夹无写入权限",
        )
        self.assertNotIn("made", web_state.STATE)

    def test_pages_are_estimated_for_every_device(self):
        got, _ = make_report(
            self.USER,
            F(
                machine=(MACHINE, SECOND_MACHINE),
                outdir=str(self.tmp),
                fname="a",
            ),
        )
        self.assertEqual((got[1], got[2]), (2, 2))

    def test_made_file_only_finds_reports_this_program_made(self):
        (self.tmp / "out").mkdir()
        got, _ = make_report(self.USER, F(outdir=str(self.tmp), fname="a"))
        self.assertEqual(web_report.made_file("a.docx", self.USER), got[0])
        self.assertIsNone(web_report.made_file("b.docx", self.USER))
        self.assertIsNone(web_report.made_file("", self.USER))
        self.assertIsNone(web_report.made_file("../a.docx", self.USER))
        self.assertIsNone(
            web_report.made_file(str(self.tmp / "a.docx"), self.USER)
        )

    def test_made_file_does_not_look_in_the_report_folder(self):
        """A file nobody registered is not a link, whatever its name (spec story 49)."""
        out = self.tmp / "out"
        out.mkdir()
        for name in ("x.pdf", "X.DOCX"):
            (out / name).write_bytes(b"1")
            self.assertIsNone(web_report.made_file(name, self.USER), name)


class Printing(unittest.TestCase):
    def test_pdf_goes_to_the_pdf_printer_module(self):
        import spm_report.pdf_print as pp

        seen = []
        with mock.patch.object(
            pp,
            "print_pdf",
            lambda path, printer: seen.append((path, printer)) or (True, ""),
        ):
            self.assertEqual(
                web_post_report.print_file("a.PDF", "HP"), (True, "")
            )
        self.assertEqual(seen, [("a.PDF", "HP")])

    def test_only_windows_can_print_word_files(self):
        with mock.patch.object(sys, "platform", "darwin"):
            self.assertEqual(
                web_post_report.print_file("a.docx"),
                (False, "请在 Windows 上打印"),
            )
            self.assertEqual(
                web_post_report.print_file("a.docx", "HP"),
                (False, "请在 Windows 上打印"),
            )

    def test_a_chosen_printer_is_used(self):
        seen = []
        with (
            mock.patch.object(sys, "platform", "win32"),
            mock.patch.object(
                output,
                "print_to",
                lambda path, printer: (
                    seen.append((path, printer)) or (True, "")
                ),
            ),
        ):
            self.assertEqual(
                web_post_report.print_file("a.docx", "HP"), (True, "")
            )
        self.assertEqual(seen, [("a.docx", "HP")])

    def test_the_default_printer_uses_the_shell_print_action(self):
        calls = []
        with (
            mock.patch.object(sys, "platform", "win32"),
            mock.patch.object(
                os,
                "startfile",
                lambda p, verb: calls.append((p, verb)),
                create=True,
            ),
        ):
            self.assertEqual(web_post_report.print_file("a.docx"), (True, ""))
        self.assertEqual(calls, [("a.docx", "print")])

    def test_no_word_or_printer_gives_a_clear_message(self):
        def boom(p, verb):
            raise OSError("no app")

        with (
            mock.patch.object(sys, "platform", "win32"),
            mock.patch.object(os, "startfile", boom, create=True),
        ):
            self.assertEqual(
                web_post_report.print_file("a.docx"),
                (False, "无法打印：未安装 Word 或 WPS，或未设置默认打印机"),
            )

    def test_a_stuck_print_dialog_does_not_hang_the_page(self):
        release = threading.Event()
        real_join = threading.Thread.join

        def stuck(p, verb):
            release.wait(5)

        with (
            mock.patch.object(sys, "platform", "win32"),
            mock.patch.object(os, "startfile", stuck, create=True),
            mock.patch.object(
                threading.Thread,
                "join",
                lambda self, timeout=None: real_join(self, 0.2),
            ),
        ):
            got = web_post_report.print_file("a.docx")
        release.set()
        self.assertEqual(
            got, (False, "打印状态未确认，请先检查 Word 或打印窗口，勿重复点击")
        )


class Opening(unittest.TestCase):
    def test_mac_opens_with_the_open_command(self):
        with (
            mock.patch.object(sys, "platform", "darwin"),
            mock.patch.object(subprocess, "Popen") as popen,
        ):
            web_report.open_file("/x/a.docx")
        popen.assert_called_once_with(["open", "/x/a.docx"])

    def test_other_systems_do_nothing_and_a_failure_is_silent(self):
        with (
            mock.patch.object(sys, "platform", "linux"),
            mock.patch.object(subprocess, "Popen") as popen,
        ):
            web_report.open_file("/x/a.docx")
        popen.assert_not_called()
        with (
            mock.patch.object(sys, "platform", "darwin"),
            mock.patch.object(subprocess, "Popen", side_effect=OSError("x")),
        ):
            self.assertIsNone(web_report.open_file("/x/a.docx"))

    def test_windows_opens_in_the_background(self):
        done = threading.Event()
        seen = []
        with (
            mock.patch.object(sys, "platform", "win32"),
            mock.patch.object(
                web_report, "_startfile", lambda p: (seen.append(p), done.set())
            ),
        ):
            self.assertIsNone(web_report.open_file("C:/a.docx"))
            self.assertTrue(done.wait(3))
        self.assertEqual(seen, ["C:/a.docx"])

    def test_startfile_swallows_errors(self):
        calls = []
        with mock.patch.object(
            os,
            "startfile",
            lambda p, verb: calls.append((p, verb)),
            create=True,
        ):
            web_report._startfile("p")
        self.assertEqual(calls, [("p", "open")])

        def boom(p, verb):
            raise OSError("x")

        with mock.patch.object(os, "startfile", boom, create=True):
            self.assertIsNone(web_report._startfile("p"))


class Running(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())

    def serve(self, body):
        class H(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                self.send_response(200)
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *a):
                pass

        httpd = http.server.HTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        self.addCleanup(httpd.server_close)
        self.addCleanup(httpd.shutdown)
        return httpd.server_address[1]

    def test_names(self):
        self.assertEqual(
            (web.LAUNCHER_NAME, web_server.PING, web.PORT_FILE),
            ("打开报告.url", b"SPMReport-running", "运行端口.txt"),
        )

    def test_nothing_running(self):
        self.assertIsNone(web.running_url(self.tmp))

    def test_a_port_nobody_listens_on_is_not_running(self):
        (self.tmp / web.PORT_FILE).write_text("1", "utf-8")
        self.assertIsNone(web.running_url(self.tmp))
        (self.tmp / web.PORT_FILE).write_text("abc", "utf-8")
        self.assertIsNone(web.running_url(self.tmp))

    def test_our_own_program_answering_ping_is_running(self):
        port = self.serve(web_server.PING)
        (self.tmp / web.PORT_FILE).write_text(f" {port}\n", "utf-8")
        self.assertEqual(web.running_url(self.tmp), f"http://127.0.0.1:{port}/")

    def test_another_program_on_that_port_is_not_ours(self):
        port = self.serve(b"something else")
        (self.tmp / web.PORT_FILE).write_text(str(port), "utf-8")
        self.assertIsNone(web.running_url(self.tmp))

    def test_launcher_dirs(self):
        with mock.patch.dict(os.environ, {"SPM_LAUNCHER_DIR": str(self.tmp)}):
            self.assertEqual(web.launcher_dirs(), [self.tmp])

    def test_launcher_dirs_without_the_override_follow_the_platform(self):
        """No SPM_LAUNCHER_DIR: none off Windows, the user's Desktop on Windows. Both are asked on any computer
        with the platform stood in (the first version asked the host and failed on Windows CI: the runner's
        real Desktop came back), and no real folder of the host is named."""
        from spm_report import web_server

        def ask(platform, environ, path_class):
            stand_in = types.SimpleNamespace(environ=environ)
            with (
                mock.patch.object(sys, "platform", platform),
                mock.patch.object(web_server, "os", stand_in),
                mock.patch.object(web_server, "Path", path_class),
            ):
                return web.launcher_dirs()

        self.assertEqual(ask("linux", {}, Path), [])
        self.assertEqual(
            ask("win32", {"USERPROFILE": r"C:\Users\x"}, PureWindowsPath),
            [PureWindowsPath(r"C:\Users\x") / "Desktop"],
        )
        self.assertEqual(ask("win32", {}, PureWindowsPath), [web.ROOT])

    def test_write_launcher_makes_an_internet_shortcut_in_every_folder(self):
        a, b = self.tmp / "a", self.tmp / "b"
        a.mkdir()
        b.mkdir()
        got = web_server.write_launcher("http://127.0.0.1:8765/", [a, b])
        self.assertEqual(got, [a / "打开报告.url", b / "打开报告.url"])
        self.assertEqual(
            (a / "打开报告.url").read_text("utf-8"),
            "[InternetShortcut]\nURL=http://127.0.0.1:8765/\n",
        )

    def test_a_folder_that_cannot_be_written_is_skipped_quietly(self):
        a = self.tmp / "a"
        a.mkdir()
        got = web_server.write_launcher("http://x/", [self.tmp / "没有", a])
        self.assertEqual(got, [a / "打开报告.url"])
        self.assertEqual(web_server.write_launcher("http://x/", []), [])

    def test_without_folders_it_uses_the_launcher_folders(self):
        with mock.patch.dict(os.environ, {"SPM_LAUNCHER_DIR": str(self.tmp)}):
            self.assertEqual(
                web_server.write_launcher("http://x/"),
                [self.tmp / "打开报告.url"],
            )


class Console(unittest.TestCase):
    def test_a_console_that_cannot_print_chinese_is_switched_to_utf8(self):
        class Bad:
            encoding = "ascii"
            reconfigured = None

            def reconfigure(self, **kw):
                self.reconfigured = kw

        bad, good = Bad(), mock.Mock(encoding="utf-8")
        with (
            mock.patch.object(sys, "stdout", bad),
            mock.patch.object(sys, "stderr", good),
        ):
            web.safe_console()
        self.assertEqual(
            bad.reconfigured,
            {"encoding": "utf-8", "errors": "replace", "line_buffering": True},
        )
        good.reconfigure.assert_not_called()

    def test_no_console_is_fine(self):
        with (
            mock.patch.object(sys, "stdout", None),
            mock.patch.object(sys, "stderr", None),
        ):
            self.assertIsNone(web.safe_console())

    def test_an_unknown_encoding_name_is_also_replaced(self):
        class Odd:
            encoding = "no-such-codec"
            done = False

            def reconfigure(self, **kw):
                self.done = True

        odd = Odd()
        with (
            mock.patch.object(sys, "stdout", odd),
            mock.patch.object(sys, "stderr", None),
        ):
            web.safe_console()
        self.assertTrue(odd.done)

    def test_a_stream_that_cannot_be_reconfigured_is_left_alone(self):
        class Fixed:
            encoding = "ascii"

        with (
            mock.patch.object(sys, "stdout", Fixed()),
            mock.patch.object(sys, "stderr", None),
        ):
            self.assertIsNone(web.safe_console())


if __name__ == "__main__":
    unittest.main()
