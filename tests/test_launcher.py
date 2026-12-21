import os
import sys
import tempfile
import unittest
import unittest.mock
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import webbrowser

from spm_report import auth, web, web_server


class WriteLauncherTest(unittest.TestCase):
    def test_writes_url_shortcut(self):
        d = Path(tempfile.mkdtemp())
        out = web_server.write_launcher("http://127.0.0.1:59904/", [d])
        f = d / "打开报告.url"
        self.assertIn(f, out)
        text = f.read_text(encoding="utf-8")
        self.assertIn("[InternetShortcut]", text)
        self.assertIn("URL=http://127.0.0.1:59904/", text)

    def test_bad_dir_does_not_raise_and_good_dir_still_written(self):
        good = Path(tempfile.mkdtemp())
        bad = Path("/no/such/dir/at/all")
        out = web_server.write_launcher("http://127.0.0.1:8765/", [bad, good])
        self.assertEqual(out, [good / "打开报告.url"])


class LauncherDirsTest(unittest.TestCase):
    def setUp(self):
        os.environ.pop("SPM_LAUNCHER_DIR", None)

    def test_off_windows_returns_empty(self):
        import unittest.mock as mock

        # The platform is asked through spm_report.host (sys.platform), so that is
        # what is stood in. Faking only os.name left a real Windows runner on Windows
        # and it built a PosixPath for the Desktop.
        with mock.patch("sys.platform", "linux"):
            self.assertEqual(web.launcher_dirs(), [])

    @unittest.skipUnless(
        os.name == "nt",
        "桌面分支造 WindowsPath，只能在真 Windows 上测；非 Windows 返回 [] 已另测",
    )
    def test_windows_returns_desktop(self):
        with unittest.mock.patch.dict(
            os.environ, {"USERPROFILE": r"C:\Users\x"}
        ):
            dirs = web.launcher_dirs()
            self.assertEqual(
                [str(p) for p in dirs], [str(Path(r"C:\Users\x") / "Desktop")]
            )

    def test_env_override_wins(self):
        folder = str(Path(tempfile.gettempdir()) / "xyz")
        os.environ["SPM_LAUNCHER_DIR"] = folder
        self.addCleanup(lambda: os.environ.pop("SPM_LAUNCHER_DIR", None))
        self.assertEqual([str(p) for p in web.launcher_dirs()], [folder])


class ServeWritesLauncherTest(unittest.TestCase):
    def setUp(self):
        d = Path(tempfile.mkdtemp())
        auth.USERS_PATH = d / "users.json"
        auth.set_password("admin", "pw-123456", role="admin")
        web.Handler.open_after = False

    def test_serve_records_port_and_removes_old_launcher(self):
        d = Path(tempfile.mkdtemp())
        (d / "打开报告.url").write_text(
            "[InternetShortcut]\nURL=http://127.0.0.1:1/\n", encoding="utf-8"
        )
        os.environ["SPM_LAUNCHER_DIR"] = str(d)
        self.addCleanup(lambda: os.environ.pop("SPM_LAUNCHER_DIR", None))
        root = Path(tempfile.mkdtemp())
        with unittest.mock.patch.object(web, "ROOT", root):
            httpd = web.serve("mock", port=0, open_browser=False)
        self.addCleanup(httpd.server_close)
        self.assertFalse((d / "打开报告.url").exists())
        self.assertEqual(
            (root / web.PORT_FILE).read_text("utf-8"),
            str(httpd.server_address[1]),
        )


class SingleInstance(unittest.TestCase):
    def test_running_url_finds_live_instance_only(self):
        import http.server
        import tempfile
        import threading
        from pathlib import Path

        from spm_report import web

        d = Path(tempfile.mkdtemp())
        self.assertIsNone(web.running_url(d))
        (d / web.PORT_FILE).write_text("1", "utf-8")
        self.assertIsNone(web.running_url(d))
        srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), web.Handler)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.shutdown)
        (d / web.PORT_FILE).write_text(str(srv.server_address[1]), "utf-8")
        self.assertEqual(
            web.running_url(d), f"http://127.0.0.1:{srv.server_address[1]}/"
        )

    def test_main_reuses_running_instance(self):
        from unittest import mock

        from spm_report import web

        with (
            mock.patch.object(
                web, "running_url", return_value="http://127.0.0.1:9/"
            ),
            mock.patch.object(web, "serve") as serve,
            mock.patch.object(webbrowser, "open") as op,
        ):
            web.main([])
        serve.assert_not_called()
        op.assert_called_once_with("http://127.0.0.1:9/")


class NoConsoleWindow(unittest.TestCase):
    def test_built_windowed_and_installer_stops_it(self):
        root = Path(__file__).resolve().parents[1]
        ps = (root / "tools" / "windows" / "build_wuying.ps1").read_text(
            encoding="utf-8-sig"
        )
        self.assertIn("--windowed --icon spm.ico --name 振动测量报告", ps)
        iss = (root / "ci" / "installer" / "SPMReport.iss").read_text(
            encoding="utf-8-sig"
        )
        self.assertIn("CloseApplications=force", iss)
        self.assertIn("taskkill.exe", iss)

    def test_safe_console_tolerates_no_stdout(self):
        import sys

        with (
            unittest.mock.patch.object(sys, "stdout", None),
            unittest.mock.patch.object(sys, "stderr", None),
        ):
            web.safe_console()


if __name__ == "__main__":
    unittest.main()
