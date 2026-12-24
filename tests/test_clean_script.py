import re
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from typing import ClassVar
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))
from spm_report import web

WIN = ROOT / "tools" / "windows"
CLEAN = WIN / "spm_clean.ps1"
PUBLISH = WIN / "spm_publish.ps1"
BAT = WIN / "spm_clean.bat"
ISS = (ROOT / "ci" / "installer" / "SPMReport.iss").read_text("utf-8")


def clean_text():
    return CLEAN.read_text("utf-8-sig")


class CoversEveryPlaceTheAppStoresData(unittest.TestCase):
    def test_account_copies(self):
        src = (ROOT / "spm_report" / "auth.py").read_text("utf-8")
        names = re.search(r"for k in \((.+?)\)\s*\]", src, re.DOTALL).group(1)
        envs = [
            n for n in re.findall(r'"(\w+)"', names) if n != "SPM_STATE_DIR"
        ]
        self.assertTrue(envs)
        for env in envs:
            self.assertIn(f"$env:{env}\\SPMReport", clean_text())

    def test_licence_date_state(self):
        src = (ROOT / "spm_report" / "license.py").read_text("utf-8")
        self.assertIn('os.environ.get("ProgramData")', src)
        self.assertIn("$env:ProgramData\\SPMReport", clean_text())
        key = re.search(
            r'CreateKey\(winreg\.HKEY_CURRENT_USER, r"(.+?)"\)', src
        ).group(1)
        self.assertIn("HKCU:\\" + key, clean_text())

    def test_install_folder_and_uninstaller_match_the_installer(self):
        app_id = re.search(r"AppId=\{\{(.+?)\}", ISS).group(1)
        self.assertIn(f"{{{app_id}}}_is1", clean_text())
        self.assertIn("DefaultDirName={localappdata}\\Programs\\SPMReport", ISS)
        self.assertIn("$env:LOCALAPPDATA\\Programs\\SPMReport", clean_text())

    def test_shortcuts(self):
        group = re.search(r"DefaultGroupName=(.+)", ISS).group(1).strip()
        self.assertIn("Start Menu\\Programs\\" + group, clean_text())
        self.assertIn(group + ".lnk", clean_text())
        self.assertIn(web.LAUNCHER_NAME, clean_text())


class OnlyTouchesSpm(unittest.TestCase):
    def test_old_folders_recognised_by_what_is_inside(self):
        for name in ("SPMReport_安装.exe", "发证工具.exe"):
            self.assertIn(name, clean_text())

    def test_keeps_the_folder_it_runs_from(self):
        self.assertIn("$PSScriptRoot", clean_text())

    def test_moves_to_a_backup_folder_never_deletes(self):
        # 11-03 真机：SSH（Session 0）里 SendToRecycleBin 报成功、实际永久删除，回收站靠不住
        self.assertIn("C:\\SPM_已清除", clean_text())
        self.assertIn("Move-Item", clean_text())
        self.assertIn("原位置.txt", clean_text())
        self.assertNotIn("SendToRecycleBin", clean_text())
        self.assertNotIn("回收站里", clean_text())


class KeyIsNeverLost(unittest.TestCase):
    def publish_text(self):
        return PUBLISH.read_text("utf-8-sig")

    def test_no_key_fails_before_anything_is_moved(self):
        s = self.publish_text()
        self.assertNotIn("PUBLISH-WARN", s)
        self.assertLess(
            s.index("PUBLISH-FAIL no key"), s.index("spm_clean.ps1")
        )

    def test_also_looks_in_the_backup(self):
        self.assertIn("C:\\SPM_已清除", self.publish_text())

    def test_empty_key_does_not_count(self):
        self.assertIn(".Length", self.publish_text())

    def test_move_never_overwrites_a_backup(self):
        for line in clean_text().splitlines():
            if "Move-Item" in line:
                self.assertNotIn("-Force", line)


class Encoding(unittest.TestCase):
    def test_powershell_files_have_bom_so_ps5_reads_chinese(self):
        for f in (CLEAN, PUBLISH):
            self.assertEqual(f.read_bytes()[:3], b"\xef\xbb\xbf", f.name)

    def test_bat_is_ascii_and_stays_open(self):
        data = BAT.read_bytes()
        self.assertTrue(all(b < 128 for b in data))
        self.assertIn(b"spm_clean.ps1", data)
        self.assertIn(b"pause", data)


class NeverInTheClientPackage(unittest.TestCase):
    def test_installer_does_not_ship_it(self):
        self.assertNotIn("spm_clean", ISS)
        self.assertEqual(list((ROOT / "ci").rglob("spm_clean*")), [])

    def test_source_zip_keeps_it_outside_the_app(self):
        import build_on_wuying as b

        with tempfile.TemporaryDirectory() as d:
            with mock.patch.object(b, "SRC", Path(d) / "src.zip"):
                b.pack()
            names = zipfile.ZipFile(Path(d) / "src.zip").namelist()
        for n in ("spm_clean.ps1", "spm_clean.bat", "spm_publish.ps1"):
            self.assertIn("win_test/" + n, names)
        self.assertEqual(
            [
                n
                for n in names
                if "spm_clean" in n and not n.startswith("win_test/")
            ],
            [],
        )


class BuildCleansUpAfterItself(unittest.TestCase):
    GOOD: ClassVar[dict] = {
        "run_id": "RID",
        "ok": True,
        "no_license_msg": "证书",
        "release": True,
        "installer": True,
        "install_ok": True,
        "upgrade_keeps_users": True,
        "spmreport_exe": True,
        "tool_exe": True,
    }

    def run_main(self, result):
        import build_on_wuying as b

        calls = []

        def fake_ps(cmd, timeout=900):
            calls.append(cmd)
            return 0, "1"

        remote = mock.Mock(**{"put_big.return_value": 0})
        with (
            mock.patch.object(b, "pack", return_value=(1, "RID")),
            mock.patch.object(b, "remote", return_value=remote),
            mock.patch.object(b, "ps", fake_ps),
            mock.patch.object(b, "result", return_value=result),
        ):
            code = b.main([])
        return code, calls

    def test_good_build_publishes_last(self):
        code, calls = self.run_main(self.GOOD)
        self.assertEqual(code, 0)
        self.assertIn("spm_publish.ps1", calls[-1])

    def test_failed_publish_fails_the_build(self):
        import build_on_wuying as b

        with mock.patch.object(b, "publish", return_value=1):
            code, _ = self.run_main(self.GOOD)
        self.assertEqual(code, 1)

    def test_failed_build_leaves_the_desktop_alone(self):
        code, calls = self.run_main(dict(self.GOOD, ok=False, step="x"))
        self.assertEqual(code, 1)
        self.assertEqual([c for c in calls if "spm_publish" in c], [])


if __name__ == "__main__":
    unittest.main()
