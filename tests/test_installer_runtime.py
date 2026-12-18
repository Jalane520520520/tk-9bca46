import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class RuntimeInstallerTest(unittest.TestCase):
    def test_offline_files_required_and_not_copied_to_application(self):
        text = (ROOT / "ci/installer/SPMReport.iss").read_text("utf-8-sig")
        self.assertIn('#include "runtime_hashes.iss"', text)
        for name in (
            "MicrosoftEdgeWebView2RuntimeInstallerX64.exe",
            "ndp48-x86-x64-allos-enu.exe",
            "install_runtime.ps1",
        ):
            line = next(
                line
                for line in text.splitlines()
                if line.startswith("Source:") and name in line
            )
            self.assertIn("dontcopy", line)
        self.assertLess(
            text.index("MicrosoftEdgeWebView2RuntimeInstallerX64.exe"),
            text.index('Source: "..\\app\\dist'),
        )

    def test_registry_detection_and_no_automatic_restart(self):
        text = (ROOT / "ci/installer/SPMReport.iss").read_text("utf-8-sig")
        self.assertIn("394802", text)
        for hive in ("HKLM32", "HKLM64", "HKCU32", "HKCU64"):
            self.assertIn(hive, text)
        self.assertIn("{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}", text)
        self.assertIn("Code = 3010", text)
        self.assertIn("Code = 1641", text)
        self.assertIn("WizardSilent", text)
        self.assertIn("MB_DEFBUTTON2", text)
        self.assertNotIn("NeedsRestart := True", text)
        self.assertIn("function PrepareToInstall", text)
        self.assertIn("RestartNeeded", text)

    def test_runtime_execution_checks_signature_hash_and_exit_code(self):
        text = (ROOT / "ci/installer/install_runtime.ps1").read_text(
            "utf-8-sig"
        )
        self.assertIn("Get-AuthenticodeSignature", text)
        self.assertIn("-ne 'Valid'", text)
        self.assertIn("Microsoft Corporation", text)
        self.assertIn("Get-FileHash", text)
        self.assertIn("-Verb RunAs", text)
        self.assertIn("-Wait -PassThru", text)
        self.assertIn("/q /norestart /ChainingPackage SPMReport", text)
        self.assertIn("/silent /install", text)
        self.assertIn("exit $process.ExitCode", text)
        self.assertLess(text.index("Get-FileHash"), text.index("Start-Process"))

    def test_install_probes_check_exit_codes_and_current_binary(self):
        for path in (
            "tools/windows/build_wuying.ps1",
            "ci/.github/workflows/lic16.yml",
        ):
            with self.subTest(path=path):
                text = (ROOT / path).read_text("utf-8-sig")
                lines = [
                    line
                    for line in text.splitlines()
                    if "Start-Process $setup " in line
                ]
                self.assertEqual(len(lines), 2)
                for line in lines:
                    self.assertIn("-PassThru", line)
                    self.assertIn("-ErrorAction Stop", line)
                self.assertIn("$install.ExitCode -ne 0", text)
                self.assertIn("$upgrade.ExitCode -ne 0", text)
                self.assertIn("Get-FileHash", text)
                self.assertIn("installed binary differs from this build", text)

    def test_upgrade_probe_restores_accounts_even_on_failure(self):
        text = (ROOT / "tools/windows/build_wuying.ps1").read_text("utf-8-sig")
        start = text.index("$had = Test-Path")
        end = text.index('$exe = "$inst', start)
        probe = text[start:end]
        self.assertIn("finally {", probe)
        restore = probe.split("finally {", 1)[1]
        self.assertIn("Move-Item", restore)
        self.assertIn("users_backup.json", restore)
        self.assertIn("account backup already exists", probe)
        self.assertLess(
            probe.index("account backup already exists"),
            probe.index("Copy-Item"),
        )
        self.assertIn("-ErrorAction Stop", probe)

    def test_build_verifies_before_compilation(self):
        text = (ROOT / "tools/windows/build_wuying.ps1").read_text("utf-8-sig")
        self.assertIn("prepare_runtimes.ps1", text)
        self.assertLess(
            text.index("prepare_runtimes.ps1"), text.index("& $iscc")
        )
        self.assertIn("Fail 'runtime verification'", text)
        prep = (ROOT / "ci/installer/prepare_runtimes.ps1").read_text(
            "utf-8-sig"
        )
        self.assertIn("Get-AuthenticodeSignature", prep)
        self.assertIn("runtime_hashes.iss", prep)
        self.assertIn("runtime_manifest.json", prep)
        self.assertIn("Get-FileHash", prep)
        self.assertNotIn("Invoke-WebRequest", prep)


if __name__ == "__main__":
    unittest.main()
