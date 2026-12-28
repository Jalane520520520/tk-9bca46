"""Lines that could be written neither to desktop.log nor to the second place wait in memory, each with its folder."""

import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from spm_report import faultlog


class LinesKeptInMemory(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        second_place = self.dir / "second"
        second_place.write_text("a file where the folder should be", "utf-8")
        for patch in (
            mock.patch.object(
                faultlog.tempfile,
                "gettempdir",
                return_value=str(second_place),
            ),
            mock.patch.object(faultlog, "kept_in_memory", []),
        ):
            patch.start()
            self.addCleanup(patch.stop)

    def blocked_folder(self, name):
        folder = self.dir / name
        folder.write_text("a file where the folder should be", "utf-8")
        return folder

    def test_a_kept_line_names_its_folder_and_its_line(self):
        folder = self.blocked_folder("log")
        faultlog.append_log(folder, "fault ABC123")
        (kept,) = faultlog.kept_in_memory
        self.assertEqual(kept.folder, str(folder))
        self.assertTrue(kept.line.endswith("fault ABC123"))

    def test_moving_one_folders_lines_leaves_another_folders_lines_kept(self):
        first = self.blocked_folder("first")
        second = self.blocked_folder("second-log")
        faultlog.append_log(first, "fault 111111")
        faultlog.append_log(second, "fault 222222")
        first.unlink()
        faultlog.append_log(first, "window_start")
        log = (first / "desktop.log").read_text("utf-8")
        self.assertIn("fault 111111", log)
        self.assertNotIn("fault 222222", log)
        self.assertEqual(
            [k.folder for k in faultlog.kept_in_memory], [str(second)]
        )


if __name__ == "__main__":
    unittest.main()
