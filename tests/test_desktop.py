import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

from spm_report import web_main_page, web_server, web_state

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from spm_report import desktop


class DesktopTest(unittest.TestCase):
    def test_profile_is_install_specific_and_outside_install(self):
        base = Path(tempfile.mkdtemp())
        a = desktop.profile_dir(Path("/one"), base)
        self.assertEqual(a, desktop.profile_dir(Path("/one"), base))
        self.assertNotEqual(a, desktop.profile_dir(Path("/two"), base))
        self.assertTrue(a.is_relative_to(base))

    def test_single_instance_and_focus_notification(self):
        with tempfile.TemporaryDirectory() as d:
            first = desktop.Instance(Path(d))
            second = desktop.Instance(Path(d))
            try:
                self.assertTrue(first.acquire())
                self.assertFalse(second.acquire())
                self.assertTrue(second.activate())
                self.assertTrue(first.wait_activation(1))
            finally:
                second.close()
                first.close()
            third = desktop.Instance(Path(d))
            try:
                self.assertTrue(third.acquire())
            finally:
                third.close()

    def test_crashed_process_does_not_leave_instance_locked(self):
        import subprocess

        with tempfile.TemporaryDirectory() as d:
            root = str(Path(__file__).resolve().parents[1])
            code = (
                "import os,sys; from pathlib import Path; "
                "from spm_report.desktop import Instance; "
                "i=Instance(Path(sys.argv[1])); assert i.acquire(); os._exit(0)"
            )
            subprocess.run(
                [sys.executable, "-c", code, d],
                cwd=root,
                check=True,
                timeout=10,
            )
            instance = desktop.Instance(Path(d))
            try:
                self.assertTrue(instance.acquire())
            finally:
                instance.close()

    def test_activity_gate_stops_new_work_and_drains_existing(self):
        gate = desktop.Activity()
        self.assertTrue(gate.enter())
        self.assertFalse(gate.begin_close())
        self.assertFalse(gate.enter())
        self.assertFalse(gate.wait_idle(0.01))
        gate.leave()
        self.assertTrue(gate.wait_idle(0.1))
        gate.cancel_close()
        self.assertTrue(gate.enter())
        gate.leave()

    def test_close_busy_window_waits_without_destroying_early(self):
        gate = desktop.Activity()
        gate.enter()
        window = mock.Mock()
        controller = desktop.CloseController(gate, window, timeout=0.5)
        self.assertFalse(controller.closing())
        window.destroy.assert_not_called()
        gate.leave()
        controller.worker.join(1)
        window.destroy.assert_called_once()
        self.assertTrue(controller.closing())

    def test_close_timeout_reopens_gate_and_reports_no_false_success(self):
        gate = desktop.Activity()
        gate.enter()
        window = mock.Mock()
        controller = desktop.CloseController(gate, window, timeout=0.01)
        self.assertFalse(controller.closing())
        controller.worker.join(1)
        window.destroy.assert_not_called()
        self.assertFalse(controller.ready)
        self.assertTrue(gate.enter())
        gate.leave()
        gate.leave()
        self.assertIn("尚未结束", str(window.evaluate_js.call_args))

    def test_missing_runtime_does_not_start_server(self):
        with (
            mock.patch.object(desktop, "windows_runtime", return_value=False),
            mock.patch.object(desktop.sys, "platform", "win32"),
            mock.patch.object(desktop, "notify") as note,
            mock.patch.object(desktop, "run_window") as run,
        ):
            self.assertEqual(desktop.main([]), 2)
        run.assert_not_called()
        self.assertIn("WebView2", note.call_args.args[0])

    def test_lazy_gui_import_failure_has_chinese_error(self):
        with (
            mock.patch.object(
                desktop, "load_gui", side_effect=ImportError("sensitive detail")
            ),
            mock.patch.object(desktop, "notify") as note,
            mock.patch.object(desktop, "log_event"),
        ):
            self.assertEqual(desktop.main([]), 2)
        self.assertNotIn("sensitive detail", note.call_args.args[0])

    def test_own_server_cleanup_preserves_newer_port_record(self):
        with tempfile.TemporaryDirectory() as d:
            record = Path(d) / "port.txt"
            record.write_text("9999")
            desktop.remove_port_record(record, 1234)
            self.assertTrue(record.exists())
            desktop.remove_port_record(record, 9999)
            self.assertFalse(record.exists())

    def test_logs_never_include_exception_message_or_traceback(self):
        with tempfile.TemporaryDirectory() as d:
            desktop.log_event(
                Path(d), "startup_failed", ValueError("password=secret")
            )
            text = (Path(d) / "desktop.log").read_text()
            self.assertIn("ValueError", text)
            self.assertNotIn("secret", text)
            self.assertNotIn("password", text)

    def test_windows_mutex_existing_instance_is_not_acquired_recursively(self):
        instance = desktop.Instance(Path(tempfile.mkdtemp()))
        kernel = mock.Mock()
        kernel.CreateMutexW.return_value = 123
        kernel.CreateEventW.return_value = 456
        instance.kernel = kernel
        with (
            mock.patch.object(desktop.sys, "platform", "win32"),
            mock.patch.object(desktop.ctypes, "set_last_error", create=True),
            mock.patch.object(
                desktop.ctypes, "get_last_error", return_value=183, create=True
            ),
        ):
            self.assertFalse(instance.acquire())
            self.assertTrue(instance.activate())
            instance.close()
        kernel.WaitForSingleObject.assert_not_called()
        kernel.ReleaseMutex.assert_not_called()
        self.assertEqual(kernel.CloseHandle.call_count, 2)

    def test_missing_dotnet_does_not_load_gui(self):
        with (
            mock.patch.object(desktop, "windows_runtime", return_value=True),
            mock.patch.object(desktop, "windows_dotnet", return_value=False),
            mock.patch.object(desktop.sys, "platform", "win32"),
            mock.patch.object(desktop, "notify") as note,
            mock.patch.object(desktop, "load_gui") as load,
        ):
            self.assertEqual(desktop.main([]), 2)
        load.assert_not_called()
        self.assertIn(".NET", note.call_args.args[0])

    def test_browser_entry_remains_available_and_packaged_entry_is_desktop(
        self,
    ):
        from spm_report import web

        self.assertTrue(callable(web.main))
        root = Path(__file__).resolve().parents[1]
        entry = (root / "ci/app/run_web.py").read_text()
        self.assertIn("spm_report.desktop", entry)
        self.assertIn("if __name__ ==", entry)

    def test_second_launch_logs_activation_without_starting_another_server(
        self,
    ):
        from spm_report import web

        instance = mock.Mock()
        instance.acquire.return_value = False
        for sent in (True, False):
            instance.activate.return_value = sent
            with (
                self.subTest(sent=sent),
                mock.patch.object(desktop, "Instance", return_value=instance),
                mock.patch.object(desktop, "log_event") as log,
                mock.patch.object(desktop, "notify") as note,
                mock.patch.object(web, "serve") as serve,
            ):
                self.assertEqual(
                    desktop.run_window(mock.Mock(), folder=Path("/test")), 0
                )
                self.assertEqual(
                    [c.args[1] for c in log.call_args_list],
                    [
                        "existing_instance",
                        "activation_sent" if sent else "activation_send_failed",
                    ],
                )
                serve.assert_not_called()
                self.assertEqual(note.called, not sent)
        self.assertEqual(instance.close.call_count, 2)

    def test_does_not_silently_open_browser_on_gui_failure(self):
        with (
            mock.patch.object(desktop, "load_gui", return_value=mock.Mock()),
            mock.patch.object(
                desktop, "run_window", side_effect=RuntimeError("detail")
            ),
            mock.patch.object(desktop, "notify") as note,
            mock.patch.object(desktop, "log_event"),
            mock.patch("webbrowser.open") as browser,
        ):
            self.assertEqual(desktop.main([]), 2)
        browser.assert_not_called()
        self.assertIn("窗口", note.call_args.args[0])


class DesktopServerTest(unittest.TestCase):
    def setUp(self):
        from spm_report import web, web_state

        self.web = web
        self.old_state = dict(web_state.STATE)
        self.old_activity = web.Handler.activity
        self.addCleanup(
            lambda: (
                web_state.STATE.clear(),
                web_state.STATE.update(self.old_state),
            )
        )
        self.addCleanup(setattr, web.Handler, "activity", self.old_activity)

    def test_gui_failure_closes_server_and_allows_relaunch(self):
        import http.server

        from spm_report import output

        gui = mock.MagicMock()
        gui.start.side_effect = RuntimeError("renderer failed")
        server = http.server.ThreadingHTTPServer(
            ("127.0.0.1", 0), self.web.Handler
        )
        port = server.server_address[1]
        old_picker = output.FOLDER_PICKER
        with (
            tempfile.TemporaryDirectory() as d,
            mock.patch.object(self.web, "ROOT", Path(d)),
            mock.patch.object(self.web, "running_url", return_value=None),
            mock.patch.object(self.web, "serve", return_value=server) as serve,
        ):
            record = Path(d) / self.web.PORT_FILE
            record.write_text(str(port))
            with self.assertRaises(RuntimeError):
                desktop.run_window(gui, folder=Path(d) / "profile")
            serve.assert_called_once_with("", port=0, open_browser=False)
            self.assertFalse(record.exists())
            self.assertEqual(server.fileno(), -1)
            self.assertIs(output.FOLDER_PICKER, old_picker)
            instance = desktop.Instance(Path(d) / "profile")
            self.assertTrue(instance.acquire())
            instance.close()

    def test_source_cleanup_failure_still_releases_server_and_instance(self):
        import http.server

        from spm_report import output

        server = http.server.ThreadingHTTPServer(
            ("127.0.0.1", 0), self.web.Handler
        )
        web_state.STATE["source"] = mock.Mock()
        web_state.STATE["source"].close.side_effect = RuntimeError(
            "close failed"
        )
        old_picker = output.FOLDER_PICKER
        with (
            tempfile.TemporaryDirectory() as d,
            mock.patch.object(self.web, "ROOT", Path(d)),
            mock.patch.object(self.web, "running_url", return_value=None),
            mock.patch.object(self.web, "serve", return_value=server),
        ):
            with self.assertRaises(RuntimeError):
                desktop.run_window(mock.MagicMock(), folder=Path(d))
            self.assertEqual(server.fileno(), -1)
            self.assertIs(output.FOLDER_PICKER, old_picker)
            instance = desktop.Instance(Path(d))
            try:
                self.assertTrue(instance.acquire())
            finally:
                instance.close()

    def test_closing_rejects_new_requests_and_idle_balances_after_failure(self):
        gate = desktop.Activity()
        self.web.Handler.activity = gate
        handler = object.__new__(self.web.Handler)
        handler.command, handler.path, handler.headers = "GET", "/", {}
        handler.log_folder = tempfile.mkdtemp()
        handler._send = mock.Mock()
        web_state.STATE["source"] = mock.Mock()
        handler._guard(
            mock.Mock(side_effect=ValueError("failed"))
        )  # answered and logged, not raised (ticket 33)
        self.assertEqual(handler._send.call_args.args[1], 500)
        self.assertEqual(gate.active, 0)
        gate.begin_close()
        operation = mock.Mock()
        handler._guard(operation)
        operation.assert_not_called()
        self.assertEqual(handler._send.call_args.args[1], 503)

    def test_unexpected_legacy_renderer_is_refused(self):
        import http.server

        class Event:
            def __init__(self):
                self.handlers = []

            def __iadd__(self, handler):
                self.handlers.append(handler)
                return self

            def set(self, renderer):
                return any(
                    handler(renderer) is False for handler in self.handlers
                )

        window = mock.Mock()
        window.events.closing = Event()
        window.events.initialized = Event()
        window.events.loaded = Event()
        gui = mock.MagicMock()
        gui.create_window.return_value = window
        gui.start.side_effect = lambda **kw: self.assertTrue(
            window.events.initialized.set("mshtml")
        )
        server = http.server.ThreadingHTTPServer(
            ("127.0.0.1", 0), self.web.Handler
        )
        with (
            tempfile.TemporaryDirectory() as d,
            mock.patch.object(self.web, "running_url", return_value=None),
            mock.patch.object(self.web, "serve", return_value=server),
            mock.patch.object(desktop, "notify") as note,
        ):
            original_start = gui.start.side_effect

            def start(**kw):
                with mock.patch.object(desktop.sys, "platform", "win32"):
                    original_start(**kw)

            gui.start.side_effect = start
            self.assertEqual(desktop.run_window(gui, folder=Path(d)), 2)
        self.assertIn("WebView2", note.call_args.args[0])
        self.assertEqual(server.fileno(), -1)

    def test_native_picker_does_not_replace_browser_path_permanently(self):
        from spm_report import output

        with mock.patch.object(
            output, "FOLDER_PICKER", return_value=(None, "")
        ) as picker:
            self.assertEqual(output.pick_folder("/test"), (None, ""))
        picker.assert_called_once_with("/test")

    def test_real_browser_backend_still_serves_without_gui(self):
        import http.server
        import urllib.request

        gate = desktop.Activity()
        self.web.Handler.activity = gate
        web_state.STATE["source"] = mock.Mock()
        server = http.server.ThreadingHTTPServer(
            ("127.0.0.1", 0), self.web.Handler
        )
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with urllib.request.urlopen(
                "http://127.0.0.1:%d/ping" % server.server_address[1]
            ) as r:
                self.assertEqual(r.read(), web_server.PING)
            self.assertTrue(gate.wait_idle(1))
        finally:
            server.shutdown()
            server.server_close()
            thread.join(2)


if __name__ == "__main__":
    unittest.main()


class DownloadLinkTest(unittest.TestCase):
    """Mac 窗口 11-16 实测：没有 download 属性时 pywebview 另开无 cookie 会话重下，存成登录页。"""

    def setUp(self):
        from spm_report import web, web_state
        from spm_report.config import Settings, load_settings
        from spm_report.sources import make_source

        self.web = web
        old = dict(web_state.STATE)
        self.addCleanup(
            lambda: (web_state.STATE.clear(), web_state.STATE.update(old))
        )
        web_state.STATE["settings"] = load_settings()
        web_state.STATE["source"] = make_source(Settings())

    def test_file_links_ask_the_window_to_download(self):
        page = web_main_page.main_page(
            ("admin", "admin"), msg="已生成", link="报告_x.docx"
        ).decode("utf-8")
        self.assertIn("<a download href='/download?f=", page)
        self.assertIn("<a download href=/demo>", page)
