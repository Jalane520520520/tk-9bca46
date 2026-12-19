import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).parent))
import build_on_wuying as b

GOOD = {
    "ok": True,
    "step": "",
    "spmreport_exe": True,
    "tool_exe": True,
    "no_license_msg": "未找到安装证书。请将以下机器码发送给供应商：8B50-263B-6811-3347",
    "secs": 46,
}


def run(result, unpack=(0, "47\r\n"), rid="RID1", argv=()):  # noqa: PLR0913
    calls = []

    def ps(cmd, timeout=900):
        calls.append(cmd)
        return unpack if "tar.exe" in cmd else (0, "log tail")

    with (
        mock.patch.object(b, "pack", return_value=(639234, rid)),
        mock.patch.object(b, "remote") as remote,
        mock.patch.object(b, "ps", side_effect=ps),
        mock.patch.object(b, "result", return_value=result),
        mock.patch.object(b.time, "sleep"),
        mock.patch.object(b, "publish", return_value=0),
    ):
        remote.return_value.put_big.return_value = 0
        return b.main(list(argv)), calls


class NoFalseGreen(unittest.TestCase):
    def test_good_build_passes(self):
        self.assertEqual(
            run({**GOOD, "run_id": "RID1"}, argv=["--testkey"])[0], 0
        )

    def test_build_rejects_stale_result(self):
        self.assertEqual(
            run({**GOOD, "run_id": "OLD"}, argv=["--testkey"])[0], 1
        )

    def test_build_rejects_failed_step(self):
        self.assertEqual(
            run(
                {**GOOD, "run_id": "RID1", "ok": False, "step": "patch_key"},
                argv=["--testkey"],
            )[0],
            1,
        )

    def test_build_rejects_unpack_failure(self):
        code, calls = run(
            {**GOOD, "run_id": "RID1"}, unpack=(1, "denied"), argv=["--testkey"]
        )
        self.assertEqual(code, 1)
        self.assertFalse(any("build_wuying.ps1" in c for c in calls))

    def test_build_rejects_missing_license_message(self):
        self.assertEqual(
            run(
                {**GOOD, "run_id": "RID1", "no_license_msg": ""},
                argv=["--testkey"],
            )[0],
            1,
        )

    def test_build_passes_run_id_to_script(self):
        _, calls = run({**GOOD, "run_id": "RID1"}, argv=["--testkey"])
        self.assertTrue(
            any("build_wuying.ps1" in c and "-RunId RID1" in c for c in calls)
        )


REL = {
    **GOOD,
    "run_id": "RID1",
    "release": True,
    "installer": True,
    "install_ok": True,
    "upgrade_keeps_users": True,
}


class ReleaseBuild(unittest.TestCase):
    def test_release_passes_switch(self):
        code, calls = run(REL, argv=["--release"])
        self.assertEqual(code, 0)
        self.assertTrue(
            any("build_wuying.ps1" in c and "-Release" in c for c in calls)
        )

    def test_default_is_release(self):
        _, calls = run(REL)
        self.assertTrue(any("-Release" in c for c in calls))

    def test_testkey_build_only_when_asked(self):
        _, calls = run({**GOOD, "run_id": "RID1"}, argv=["--testkey"])
        self.assertFalse(any("-Release" in c for c in calls))

    def test_release_rejects_missing_installer_or_install(self):
        for k in ("installer", "install_ok", "upgrade_keeps_users", "release"):
            self.assertEqual(
                run({**REL, k: False}, argv=["--release"])[0], 1, k
            )

    def test_pack_ships_installer_script(self):
        import tempfile
        import zipfile

        with tempfile.TemporaryDirectory() as d:
            with mock.patch.object(b, "SRC", Path(d) / "src.zip"):
                b.pack()
            names = zipfile.ZipFile(Path(d) / "src.zip").namelist()
        self.assertIn("installer/SPMReport.iss", names)


class WaitForThisRun(unittest.TestCase):
    @mock.patch("build_on_wuying.time.sleep")
    def test_waits_until_result_has_this_run_id(self, _sleep):
        seq = iter(
            [None, {**GOOD, "run_id": "OLD"}, {**GOOD, "run_id": "RID1"}]
        )
        with (
            mock.patch.object(b, "pack", return_value=(1, "RID1")),
            mock.patch.object(b, "remote") as remote,
            mock.patch.object(b, "ps", return_value=(0, "47")),
            mock.patch.object(b, "result", side_effect=lambda _root: next(seq)),
        ):
            remote.return_value.put_big.return_value = 0
            self.assertEqual(b.main(["--testkey"]), 0)

    @mock.patch("build_on_wuying.time.sleep")
    def test_gives_up_when_result_never_arrives(self, _sleep):
        with (
            mock.patch.object(b, "pack", return_value=(1, "RID1")),
            mock.patch.object(b, "remote") as remote,
            mock.patch.object(b, "ps", return_value=(0, "47")),
            mock.patch.object(b, "result", return_value=None),
        ):
            remote.return_value.put_big.return_value = 0
            self.assertEqual(b.main(["--testkey"]), 1)


if __name__ == "__main__":
    unittest.main()


TEST_PKG = {
    **GOOD,
    "run_id": "RID1",
    "release": True,
    "installer": True,
    "build_only": True,
    "no_runtimes": True,
}
HERE = Path(__file__).resolve().parent
PS1 = (HERE / "windows" / "build_wuying.ps1").read_text(encoding="utf-8-sig")
ISS = (HERE.parent / "ci" / "installer" / "SPMReport.iss").read_text(
    encoding="utf-8-sig"
)


class NoRuntimesTestBuild(unittest.TestCase):
    def test_flag_reaches_script(self):
        code, calls = run(TEST_PKG, argv=["--build-only", "--no-runtimes"])
        self.assertEqual(code, 0)
        self.assertTrue(
            any(
                "build_wuying.ps1" in c
                and "-NoRuntimes" in c
                and "-BuildOnly" in c
                for c in calls
            )
        )

    def test_requires_build_only(self):
        with self.assertRaises(SystemExit):
            b.main(["--no-runtimes"])

    def test_result_must_confirm_no_runtimes(self):
        self.assertEqual(
            run(
                {**TEST_PKG, "no_runtimes": False},
                argv=["--build-only", "--no-runtimes"],
            )[0],
            1,
        )

    def test_script_skips_runtime_check_and_names_test_setup(self):
        self.assertIn("[switch]$NoRuntimes", PS1)
        self.assertIn("/DNoRuntimes", PS1)
        self.assertIn("振动测量报告_测试版_安装.exe", PS1)
        self.assertRegex(
            PS1, r"if \(-not \$NoRuntimes\) \{[^}]*prepare_runtimes\.ps1"
        )

    def test_installer_without_runtimes_stops_instead_of_installing(self):
        self.assertIn("#ifndef NoRuntimes", ISS)
        self.assertIn("OutputBaseFilename=振动测量报告_测试版_安装", ISS)
        self.assertIn("本测试版没有带运行组件", ISS)
        head = ISS.split("[Setup]")[0]
        self.assertIn(
            '#ifndef NoRuntimes\n#include "runtime_hashes.iss"',
            head.replace("\r\n", "\n"),
        )


class RequirementsReadableOnChineseWindows(unittest.TestCase):
    """11-24: pip on 无影 reads requirements.txt as GBK; a UTF-8 Chinese comment (added 11-16) broke the build at pip."""

    def test_requirements_is_ascii(self):
        data = (HERE.parent / "ci" / "app" / "requirements.txt").read_bytes()
        bad = [
            i
            for i, ln in enumerate(data.splitlines(), 1)
            if any(c > 127 for c in ln)
        ]
        self.assertEqual(
            bad,
            [],
            f"non-ASCII on lines {bad}: pip on Chinese Windows decodes this file as GBK",
        )
