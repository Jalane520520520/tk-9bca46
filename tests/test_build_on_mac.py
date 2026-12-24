import importlib.util
import json
import shutil
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location(
    "build_on_mac", ROOT / "tools" / "build_on_mac.py"
)
bom = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bom)
PS1 = (ROOT / "tools" / "windows" / "build_wuying.ps1").read_text("utf-8-sig")


def ps1_flags(name):
    line = next(
        ln
        for ln in PS1.splitlines()
        if "-m PyInstaller" in ln and f"--name {name}" in ln
    )
    return line.split("-m PyInstaller", 1)[1].split("|")[0].split()


def builds_everything(args, cwd, log, timeout):
    """Stands in for Wine: writes the files the real tools would."""
    folder = Path(cwd)
    if str(args[0]).endswith("ISCC.exe"):
        (folder / "out" / f"{bom.NAME}_测试版_安装.exe").write_bytes(b"setup")
    if "PyInstaller" in args:
        dist = folder / "dist"
        if "--onedir" in args:
            (dist / bom.NAME).mkdir(parents=True, exist_ok=True)
            (dist / bom.NAME / f"{bom.NAME}.exe").write_bytes(b"exe")
        else:
            (dist / "发证工具.exe").write_bytes(b"tool")
    return 0


class SameStepsAsWuying(unittest.TestCase):
    def _mac_calls(self):
        calls = []

        def fake_wine(args, cwd, log, timeout):
            calls.append([str(a) for a in args])
            return builds_everything(args, cwd, log, timeout)

        import tempfile

        tmp = Path(tempfile.mkdtemp())
        with (
            mock.patch.object(bom, "wine", side_effect=fake_wine),
            mock.patch.object(bom, "WORK", tmp),
            mock.patch.object(bom, "WINE", tmp),
            mock.patch.object(bom, "ISCC", tmp / "ISCC.exe"),
            mock.patch.object(bom, "PREFIX", tmp / "p"),
        ):
            (tmp / "p" / "drive_c" / "Python312").mkdir(parents=True)
            (tmp / "p" / "drive_c" / "Python312" / "python.exe").write_bytes(
                b""
            )
            (
                tmp / "p" / "drive_c" / "Python312" / f"py{bom.PY_VER}.txt"
            ).write_text(bom.PY_VER)
            (tmp / "ISCC.exe").write_bytes(b"")
            code = bom.build(no_runtimes=True)
        return code, calls

    def test_pyinstaller_flags_match_ps1(self):
        code, calls = self._mac_calls()
        self.assertEqual(code, 0)
        for name in (bom.NAME, "发证工具"):
            mac = next(c for c in calls if "PyInstaller" in c and name in c)
            mac = mac[mac.index("PyInstaller") + 1 :]
            want = [
                f.strip('"').replace("tools/", "tools\\")
                for f in ps1_flags(name)
            ]
            self.assertEqual(mac, want, name)

    def test_pip_same_mirror_and_packages(self):
        line = next(ln for ln in PS1.splitlines() if "-m pip install" in ln)
        want = line.split("-m pip install", 1)[1].split()
        want = [w for w in want if w != "-q"]
        self.assertEqual(bom.PIP[3:], want)

    def test_iscc_builds_test_installer(self):
        _, calls = self._mac_calls()
        iscc = next(c for c in calls if c[0].endswith("ISCC.exe"))
        self.assertEqual(iscc[1:], ["/DNoRuntimes", r"installer\SPMReport.iss"])

    def test_release_key_checked(self):
        self.assertIn(bom.RELEASE_PUB, PS1)


class LeavesOnlyTheResult(unittest.TestCase):
    """A build's work folder is about 373 MB, so a few builds fill the Mac's disk."""

    def setUp(self):
        import tempfile

        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp)
        python = tmp / "p" / "drive_c" / "Python312"
        python.mkdir(parents=True)
        (python / "python.exe").write_bytes(b"")
        (python / f"py{bom.PY_VER}.txt").write_text(bom.PY_VER)
        (tmp / "ISCC.exe").write_bytes(b"")
        self.tmp = tmp
        self.builds = tmp / "spm-build"
        # ship_mac.py's WARM, a sibling of every work folder.
        self.warm = self.builds / "fast" / "app" / "warm.txt"
        self.warm.parent.mkdir(parents=True)
        self.warm.write_text("ship_mac.py's")

    def _build(self, wine):
        with (
            mock.patch.object(bom, "wine", side_effect=wine),
            mock.patch.object(bom, "WORK", self.builds),
            mock.patch.object(bom, "WINE", self.tmp),
            mock.patch.object(bom, "ISCC", self.tmp / "ISCC.exe"),
            mock.patch.object(bom, "PREFIX", self.tmp / "p"),
        ):
            return bom.build(no_runtimes=True)

    def _work(self):
        (work,) = (d for d in self.builds.iterdir() if d.name != "fast")
        return work

    def _result(self):
        text = (self._work() / bom.OUT / "build_result.json").read_text("utf-8")
        return json.loads(text)

    def assert_only_out_left(self):
        self.assertEqual([p.name for p in self._work().iterdir()], [bom.OUT])

    def test_a_finished_build_leaves_only_out(self):
        self.assertEqual(self._build(builds_everything), 0)
        self.assert_only_out_left()

    def test_the_installer_and_the_result_stay(self):
        self._build(builds_everything)
        result = self._result()
        self.assertTrue(result["ok"])
        self.assertEqual(Path(result["installer"]).read_bytes(), b"setup")

    def test_a_failed_build_leaves_only_out(self):
        self.assertEqual(self._build(lambda *_: 1), 1)
        self.assert_only_out_left()

    def test_an_interrupted_build_leaves_only_out(self):
        def interrupted(*_):
            raise KeyboardInterrupt

        with self.assertRaises(KeyboardInterrupt):
            self._build(interrupted)
        self.assert_only_out_left()

    def test_a_full_disk_is_written_into_the_result(self):
        def disk_full(*_):
            raise OSError(28, "No space left on device")

        self.assertEqual(self._build(disk_full), 1)
        self.assertIn("No space left on device", self._result()["error"])
        self.assert_only_out_left()

    def test_a_cleanup_that_fails_does_not_change_the_result(self):
        with mock.patch.object(
            bom.shutil, "rmtree", side_effect=OSError("busy")
        ):
            self.assertEqual(self._build(builds_everything), 0)
        self.assertTrue(self._result()["ok"])

    def test_the_warm_folder_of_ship_mac_stays(self):
        self._build(builds_everything)
        self.assertEqual(self.warm.read_text(), "ship_mac.py's")


class StopsWineOnCtrlC(unittest.TestCase):
    """Wine's programs outlive Ctrl-C and keep writing into the folder being cleared."""

    def test_ctrl_c_stops_wineserver(self):
        import tempfile

        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp)
        calls = []

        def run(cmd, **_):
            calls.append(cmd)
            if len(calls) == 1:
                raise KeyboardInterrupt

        with mock.patch.object(bom.subprocess, "run", side_effect=run):
            with self.assertRaises(KeyboardInterrupt):
                bom.wine(["python.exe"], tmp, tmp / "build.log", 60)
        self.assertEqual(calls[1], [str(bom.WINE.parent / "wineserver"), "-k"])


class RefusesWhatItCannotDo(unittest.TestCase):
    def test_wrong_python_refused(self):
        import tempfile

        tmp = Path(tempfile.mkdtemp())
        (tmp / "drive_c" / "Python312").mkdir(parents=True)
        (tmp / "drive_c" / "Python312" / "python.exe").write_bytes(b"")
        (tmp / "ISCC.exe").write_bytes(b"")
        with (
            mock.patch.object(bom, "WINE", tmp),
            mock.patch.object(bom, "PREFIX", tmp),
            mock.patch.object(bom, "ISCC", tmp / "ISCC.exe"),
        ):
            with self.assertRaisesRegex(bom.Stop, bom.PY_VER):
                bom.build(no_runtimes=True)

    def test_full_release_refused(self):
        with self.assertRaises(bom.Stop):
            bom.build(no_runtimes=False)

    def test_missing_tools_say_run_setup(self):
        with mock.patch.object(bom, "WINE", Path("/nonexistent/wine")):
            with self.assertRaisesRegex(bom.Stop, "--setup"):
                bom.build(no_runtimes=True)


if __name__ == "__main__":
    unittest.main()
