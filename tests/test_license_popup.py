import gc
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import tkinter as tk

from spm_report import license as lic

try:
    tk.Tk().destroy()
    HAS_TK = True
except tk.TclError:  # no screen to open a window on
    HAS_TK = False

# The popup opens on the Client's Windows PC and on the developer's Mac. The Linux machines
# that run these tests have no screen, so Tk cannot open a window there.
NO_SCREEN = "Linux 上没有屏幕，Tk 开不了窗口：弹窗只在 Windows 和 Mac 上开"


@unittest.skipIf(sys.platform == "linux", NO_SCREEN)
class PopupBuildTest(unittest.TestCase):
    def test_popup_builds_with_machine_code(self):
        root = tk.Tk()
        root.withdraw()
        w = lic._build_popup(root, lic.M_NO + "5F9A-C2CC-79CD-6131")
        self.assertEqual(w["code"].get(), "5F9A-C2CC-79CD-6131")
        self.assertEqual(w["buttons"], ["复制", "导入证书", "关闭"])
        root.destroy()

    def test_popup_builds_without_code(self):
        root = tk.Tk()
        root.withdraw()
        w = lic._build_popup(root, lic.M_BAD)
        self.assertEqual(w["code"].get(), "")
        root.destroy()


def _popup_fails(root, why):
    """A plain function, not a Mock: a Mock keeps the Tk window in its call record,
    so the garbage collector frees it later on whatever thread runs then, and Tcl
    stops the whole process when a Tk window is freed on another thread."""
    raise OSError("boom")


class PopupErrorTest(unittest.TestCase):
    def test_popup_error_leaves_trace(self):
        with (
            tempfile.TemporaryDirectory() as d,
            mock.patch.object(lic, "_build_popup", _popup_fails),
            mock.patch.dict(os.environ, {"SPM_NO_GUI": ""}),
            mock.patch("builtins.input", return_value=""),
        ):
            lic.notify(lic.M_NO + "5F9A-C2CC-79CD-6131", folder=Path(d))
            t = (Path(d) / "弹窗错误.txt").read_text("utf-8")
            self.assertIn("boom" if HAS_TK else "tkinter", t)
            self.assertIn("5F9A-C2CC-79CD-6131", t)

    def test_popup_error_frees_its_window_on_the_spot(self):
        gc.collect()
        gc.disable()
        self.addCleanup(gc.enable)
        self.test_popup_error_leaves_trace()
        left = [
            o
            for o in gc.get_objects()
            if type(o).__module__ == "tkinter" and type(o).__name__ == "Tk"
        ]
        self.assertEqual(
            left, [], "a Tk window waits for the garbage collector"
        )

    def test_no_gui_env_skips(self):
        with (
            mock.patch.dict(os.environ, {"SPM_NO_GUI": "1"}),
            mock.patch.object(lic, "_build_popup") as b,
        ):
            lic.notify("x")
            b.assert_not_called()


@unittest.skipIf(sys.platform == "linux", NO_SCREEN)
class PopupImportTest(unittest.TestCase):
    def _popup(self, result):
        root = tk.Tk()
        self.addCleanup(
            lambda: root.winfo_exists() and root.destroy() if False else None
        )
        ui = lic._build_popup(root, lic.M_NO + "ABCD-1234-EF56-7890")
        with mock.patch.object(lic, "import_license", return_value=result):
            ui["import_path"](Path("x.lic"))
        return root, ui

    def test_good_import_closes_popup_and_says_imported(self):
        root, ui = self._popup((True, lic.M_IMPORTED))
        self.assertTrue(ui["state"]["imported"])
        with self.assertRaises(tk.TclError):
            root.winfo_exists()

    def test_bad_import_stays_open_with_reason(self):
        root, ui = self._popup((False, lic.M_BAD))
        self.assertFalse(ui["state"]["imported"])
        self.assertEqual(ui["msg"].get(), lic.M_BAD)
        root.destroy()
