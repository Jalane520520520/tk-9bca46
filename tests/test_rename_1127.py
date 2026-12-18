import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
NAME = "振动测量报告"
PS1 = (ROOT / "tools" / "windows" / "build_wuying.ps1").read_text("utf-8-sig")
ISS = (ROOT / "ci" / "installer" / "SPMReport.iss").read_text("utf-8-sig")
YML = (ROOT / "ci" / ".github" / "workflows" / "lic16.yml").read_text("utf-8")


class VisibleNames(unittest.TestCase):
    def test_build_names_the_exe(self):
        self.assertIn(f"--name {NAME} --collect-submodules", PS1)
        self.assertIn(f"--name {NAME} --collect-submodules", YML)
        for text in (PS1, YML):
            self.assertNotIn("--name SPMReport", text)
            self.assertNotIn("dist/SPMReport", text)
            self.assertNotIn("dist\\SPMReport", text)

    def test_installer_files_and_shortcuts(self):
        self.assertIn(f"OutputBaseFilename={NAME}_测试版_安装", ISS)
        self.assertIn(f"OutputBaseFilename={NAME}_安装", ISS)
        self.assertIn(f"{NAME}_测试版_安装.exe", PS1)
        self.assertIn(f'Filename: "{{app}}\\{NAME}.exe"', ISS)
        self.assertIn(f"UninstallDisplayIcon={{app}}\\{NAME}.exe", ISS)
        self.assertNotIn("SPMReport_", ISS)
        self.assertNotIn("SPMReport_", PS1)

    def test_selfcheck_and_print_queue(self):
        for rel in ("spm_report/selfcheck.py", "spm_report/pdf_print.py"):
            for base in (ROOT, ROOT / "ci" / "app"):
                text = (base / rel).read_text("utf-8")
                self.assertNotIn("SPM 报告程序", text)
                self.assertNotIn("SPM 振动测量报告", text)
                self.assertNotIn("'SPM report'", text)
        text = (ROOT / "spm_report" / "selfcheck.py").read_text("utf-8")
        self.assertTrue(f"'{NAME}.exe'" in text or f'"{NAME}.exe"' in text)


class CustomerDataStays(unittest.TestCase):
    def test_folder_registry_appid_unchanged(self):
        self.assertIn("DefaultDirName={localappdata}\\Programs\\SPMReport", ISS)
        self.assertIn("AppId={{9AAA5507-6388-429C-A8B9-1B7A05D57C65}", ISS)
        self.assertIn(
            r"Software\SPMReport",
            (ROOT / "spm_report" / "license.py").read_text("utf-8"),
        )

    def test_upgrade_removes_old_exe_after_closing_it(self):
        self.assertRegex(
            ISS,
            r'\[InstallDelete\]\s*\nType: files; Name: "\{app\}\\SPMReport\.exe"',
        )
        prep = ISS[ISS.index("function PrepareToInstall") :]
        self.assertIn("/F /IM SPMReport.exe", prep)
        self.assertLess(
            prep.index("Result := CheckPrerequisites"),
            prep.index("if Result = '' then"),
        )
        self.assertLess(
            prep.index("if Result = '' then"),
            prep.index("/F /IM SPMReport.exe"),
        )
        self.assertIn(f"/F /IM {NAME}.exe", ISS[ISS.index("[UninstallRun]") :])

    def test_upgrade_closes_running_new_name_too(self):
        prep = ISS[
            ISS.index("function PrepareToInstall") : ISS.index(
                "end;", ISS.index("function PrepareToInstall")
            )
        ]
        self.assertIn(f"/F /IM {NAME}.exe", prep)
        self.assertLess(
            prep.index("if Result = '' then"), prep.index(f"/F /IM {NAME}.exe")
        )


class CopiesIdentical(unittest.TestCase):
    def test_two_code_copies(self):
        for rel in ("selfcheck.py", "pdf_print.py"):
            self.assertEqual(
                (ROOT / "spm_report" / rel).read_bytes(),
                (ROOT / "ci" / "app" / "spm_report" / rel).read_bytes(),
                rel,
            )


if __name__ == "__main__":
    unittest.main()
