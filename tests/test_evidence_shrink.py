"""Before/after screenshots load fast in a pull request: at most 300 KB, still PNG,
and one already that small is left untouched (scripts/evidence.sh)."""

import importlib.util
import os
import tempfile
import unittest
from pathlib import Path

from PIL import Image

SHRINK = (
    Path(__file__).resolve().parents[1] / "tools" / "evidence" / "shrink.py"
)
spec = importlib.util.spec_from_file_location("shrink", SHRINK)
shrink = importlib.util.module_from_spec(spec)
spec.loader.exec_module(shrink)


class Shrink(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)

    def test_a_large_screenshot_ends_at_most_300_kb_and_still_a_png(self):
        path = self.folder / "after.png"
        Image.frombytes("RGB", (1180, 720), os.urandom(1180 * 720 * 3)).save(
            path
        )
        self.assertGreater(path.stat().st_size, shrink.MAX_BYTES)
        self.assertLessEqual(shrink.shrink(path), shrink.MAX_BYTES)
        self.assertEqual(Image.open(path).format, "PNG")

    def test_a_small_screenshot_is_left_as_it_is(self):
        path = self.folder / "before.png"
        Image.new("RGB", (1180, 720), (160, 30, 40)).save(path)
        kept = path.read_bytes()
        shrink.shrink(path)
        self.assertEqual(path.read_bytes(), kept)

    def test_a_screenshot_that_cannot_fit_raises_instead_of_staying_too_big(
        self,
    ):
        path = self.folder / "after.png"
        Image.frombytes("RGB", (300, 2000), os.urandom(300 * 2000 * 3)).save(
            path
        )
        with self.assertRaises(shrink.TooBig):
            shrink.shrink(path)


if __name__ == "__main__":
    unittest.main()
