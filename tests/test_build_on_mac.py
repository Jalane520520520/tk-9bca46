import importlib.util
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
        l
        for l in PS1.splitlines()  # noqa: E741
        if "-m PyInstaller" in l and f"--name {name}" in l
    )
    return line.split("-m PyInstaller", 1)[1].split("|")[0].split()


class SameStepsAsWuying(unittest.TestCase):
    def _mac_calls(self):
        calls = []

        def fake_wine(args, cwd, log, timeout):
            calls.append([str(a) for a in args])
            if args and str(args[0]).endswith("ISCC.exe"):
                out = Path(cwd) / "out" / f"{bom.NAME}_测试版_安装.exe"
                out.write_bytes(b"setup")
            if "PyInstaller" in args:
                app = Path(cwd)
                if "--onedir" in args:
                    (app / "dist" / bom.NAME).mkdir(parents=True, exist_ok=True)
                    (app / "dist" / bom.NAME / f"{bom.NAME}.exe").write_bytes(
                        b"exe"
                    )
                else:
                    (app / "dist" / "发证工具.exe").write_bytes(b"tool")
            return 0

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
        line = next(l for l in PS1.splitlines() if "-m pip install" in l)  # noqa: E741
        want = line.split("-m pip install", 1)[1].split()
        want = [w for w in want if w != "-q"]
        self.assertEqual(bom.PIP[3:], want)

    def test_iscc_builds_test_installer(self):
        _, calls = self._mac_calls()
        iscc = next(c for c in calls if c[0].endswith("ISCC.exe"))
        self.assertEqual(iscc[1:], ["/DNoRuntimes", r"installer\SPMReport.iss"])

    def test_release_key_checked(self):
        self.assertIn(bom.RELEASE_PUB, PS1)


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
