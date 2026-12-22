import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
CI = HERE.parent / "ci"
FIX = HERE / "fixtures"
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE.parent / "tools"))
import license_tool as lt  # noqa: E402
import make_license as ml  # noqa: E402

from spm_report import auth  # noqa: E402
from spm_report import license as lic  # noqa: E402


class ReleaseKeyTest(unittest.TestCase):
    def test_program_trusts_release_key(self):
        d = json.loads((FIX / "release_key_sample.lic").read_text("utf-8"))
        self.assertTrue(lic._verify(d["signature"], lic.payload_bytes(d), None))

    def test_ci_never_makes_a_new_release_key(self):
        y = (CI / ".github/workflows/lic16.yml").read_text("utf-8")
        self.assertIn("\n  release:", y, "lic16.yml 里要有 release 这个 job")
        release = y.split("\n  release:")[1]
        nxt = [
            i
            for i, line in enumerate(release.split("\n")[1:])
            if line.startswith("  ")
            and not line.startswith("   ")
            and line.strip().endswith(":")
        ]
        if nxt:
            release = "\n".join(release.split("\n")[: nxt[0] + 1])
        self.assertNotIn("newkey", release)
        self.assertNotIn("patch_key", release)


class ToolKeyTest(unittest.TestCase):
    def test_tool_uses_key_next_to_exe(self):
        d = Path(tempfile.mkdtemp())
        (d / "key.pem").write_text("x")
        with mock.patch.dict(os.environ):
            os.environ.pop("SPM_LICENSE_KEY", None)
            self.assertEqual(ml.default_key_path(d), d / "key.pem")

    def test_env_wins(self):
        with mock.patch.dict(os.environ, {"SPM_LICENSE_KEY": "/x/y.pem"}):
            self.assertEqual(
                ml.default_key_path(Path(tempfile.mkdtemp())), Path("/x/y.pem")
            )

    def test_missing_key_says_chinese(self):
        with self.assertRaises(FileNotFoundError) as e:
            ml.load_key(Path(tempfile.mkdtemp()) / "key.pem")
        self.assertIn("缺私钥文件 key.pem", str(e.exception))

    def test_issue_without_key_returns_chinese(self):
        t = tempfile.mkdtemp()
        r = lt.cli(
            type(
                "A",
                (),
                dict(
                    cmd="issue",
                    key=str(Path(t) / "key.pem"),
                    customer="甲",
                    machine="AAAA-1111-BBBB-2222",
                    expires="",
                    out=t,
                    ledger=t,
                ),
            )()
        )
        self.assertFalse(r["ok"])
        self.assertIn("缺私钥文件 key.pem", r["msg"])


class InstallerTest(unittest.TestCase):
    ISS = CI / "installer" / "SPMReport.iss"

    def test_installer_user_dir_no_admin_fixed_id(self):
        t = self.ISS.read_text("utf-8-sig")
        self.assertIn("PrivilegesRequired=lowest", t)
        self.assertIn(r"DefaultDirName={localappdata}\Programs\SPMReport", t)
        self.assertIn("AppId={{9AAA5507-6388-429C-A8B9-1B7A05D57C65}", t)
        self.assertIn("OutputBaseFilename=振动测量报告_安装", t)
        for f in (
            "license.lic",
            "users.json",
            "settings.ini",
            "license_state.json",
            "report_db.json",
            "machine_id.json",
            "last_seen.json",
            "pc_hardware_uuid.json",
        ):
            self.assertIn(f, t.split("Excludes:")[1].split("\n")[0], f)

    def test_upgrade_keeps_customer_ui_settings(self):
        t = self.ISS.read_text("utf-8-sig")
        self.assertIn(
            "ui_settings.json", t.split("Excludes:")[1].split("\n")[0]
        )
        line = [
            ln
            for ln in t.splitlines()
            if ln.startswith("Source:")
            and "ui_settings.json" in ln
            and "Excludes" not in ln
        ]
        # 新装没有任何报警值（Jalane 12-18，工单 48）：不带默认的 ui_settings.json
        self.assertEqual(line, [], "ui_settings.json 不随包带")

    def test_ci_release_asserts_release_key(self):
        y = (CI / ".github/workflows/lic16.yml").read_text("utf-8")
        self.assertIn(
            "cEOPnXLXPwZn44+/rUA4MVAK/27FrBn5QotEYdvJtdw=",
            y.split("\n  release:")[1].split("\n  A:")[0],
        )

    def test_wuying_release_build_keeps_release_key(self):
        t = (HERE.parent / "tools" / "windows" / "build_wuying.ps1").read_text(
            "utf-8-sig"
        )
        self.assertIn("[switch]$Release", t)
        rel = t.split("if ($Release)")[1].split("} else {")[0]
        self.assertIn("cEOPnXLXPwZn44+/rUA4MVAK/27FrBn5QotEYdvJtdw=", rel)
        self.assertNotIn("newkey", rel)
        self.assertNotIn("patch_key", rel)
        self.assertIn("iscc", t.lower())

    def test_wuying_upgrade_probe_restores_real_users(self):
        t = (HERE.parent / "tools" / "windows" / "build_wuying.ps1").read_text(
            "utf-8-sig"
        )
        self.assertIn("users_backup.json", t)
        self.assertIn(
            'if ($had) { Move-Item "$inst\\users_backup.json" "$inst\\users.json" -Force -ErrorAction Stop }',
            t,
        )
        self.assertIn("finally {", t)


class SetupTest(unittest.TestCase):
    def setUp(self):
        self.p = Path(tempfile.mkdtemp()) / "users.json"

    def test_fresh_needs_setup(self):
        self.assertTrue(auth.needs_setup(self.p))

    def test_setup_creates_admin(self):
        self.assertTrue(auth.setup_admin("Myboss-123456", path=self.p))
        self.assertFalse(auth.needs_setup(self.p))
        self.assertEqual(
            auth.verify("admin", "Myboss-123456", path=self.p), "admin"
        )

    def test_setup_rejects_short_password(self):
        with self.assertRaises(ValueError):
            auth.setup_admin("123", path=self.p)
        self.assertTrue(auth.needs_setup(self.p))

    def test_setup_twice_refused(self):
        auth.setup_admin("Myboss-123456", path=self.p)
        self.assertFalse(auth.setup_admin("Other-123456", path=self.p))
        self.assertEqual(
            auth.verify("admin", "Myboss-123456", path=self.p), "admin"
        )


class SetupWebTest(unittest.TestCase):
    def test_first_run_setup_then_login(self):
        import http.client
        import threading

        from spm_report import web, web_state

        d = tempfile.mkdtemp()
        auth.USERS_PATH = Path(d) / "users.json"
        web.Handler.open_after = False
        httpd = web.serve("csv", port=0, open_browser=False)
        web_state.STATE["settings"].output_dir = Path(d)
        port = httpd.server_address[1]
        threading.Thread(target=httpd.serve_forever, daemon=True).start()

        def req(method, path, form=None, cookie=""):
            import urllib.parse as up

            c = http.client.HTTPConnection("127.0.0.1", port)
            body = up.urlencode(form or {}, doseq=True)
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
            return r.status, r.read().decode("utf-8")

        try:
            _, h = req("GET", "/")
            self.assertIn("设置管理员密码", h)
            _, h = req("POST", "/setup", {"new": "123", "confirm": "123"})
            self.assertIn("密码不符合要求：至少 8 位", h)
            _, h = req(
                "POST",
                "/setup",
                {"new": "Myboss-123456", "confirm": "Nope-654321"},
            )
            self.assertIn("两次输入的密码不一致", h)
            _, h = req(
                "POST",
                "/setup",
                {"new": "Myboss-123456", "confirm": "Myboss-123456"},
            )
            self.assertNotIn("恢复码", h)
            self.assertIn("设置完成", h)
            _, h = req("GET", "/")
            self.assertNotIn("设置管理员密码", h)
            self.assertEqual(auth.verify("admin", "Myboss-123456"), "admin")
        finally:
            httpd.shutdown()


if __name__ == "__main__":
    unittest.main()
