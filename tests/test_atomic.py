"""spm_report.atomic.write_atomic: the one safe write of a state file (ticket 22), tested at the function itself.

A save writes a temp file and replaces the real file; a failure at any point leaves the old file
and no temp file. The saves of the settings, accounts and licence state through this function are
in tests/test_atomic_save.py.
"""

import os
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

from spm_report import atomic

REAL_REPLACE = os.replace


class WriteAtomic(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)

    def leftovers(self):
        return sorted(
            p.name for p in self.dir.iterdir() if p.name.endswith(".tmp")
        )

    def test_text_is_written_in_its_encoding_and_bytes_as_they_are(self):
        atomic.write_atomic(self.dir / "a.txt", "设备", encoding="gbk")
        self.assertEqual(
            (self.dir / "a.txt").read_bytes(), "设备".encode("gbk")
        )
        atomic.write_atomic(self.dir / "b.bin", b"\x00\xff")
        self.assertEqual((self.dir / "b.bin").read_bytes(), b"\x00\xff")
        self.assertEqual(self.leftovers(), [])

    def test_a_target_that_stays_locked_raises_after_the_last_try_and_leaves_no_temp(
        self,
    ):
        (self.dir / "a.txt").write_text("old")
        with (
            mock.patch(
                "os.replace", side_effect=PermissionError("in use")
            ) as replace,
            mock.patch("time.sleep") as sleep,
        ):
            with self.assertRaises(PermissionError):
                atomic.write_atomic(self.dir / "a.txt", "new")
        self.assertEqual(replace.call_count, atomic.REPLACE_TRIES)
        self.assertEqual(sleep.call_count, atomic.REPLACE_TRIES - 1)
        self.assertEqual((self.dir / "a.txt").read_text(), "old")
        self.assertEqual(self.leftovers(), [])

    def test_a_save_that_is_stuck_does_not_hold_up_another_save(self):
        """The wait for a locked file (a virus scanner, an open Word) is that file's own."""
        stuck, release = threading.Event(), threading.Event()

        def replace(src, dst):
            if Path(dst).name == "a.txt":
                stuck.set()
                release.wait(10)
            return REAL_REPLACE(src, dst)

        with mock.patch("os.replace", replace):
            first = threading.Thread(
                target=atomic.write_atomic, args=(self.dir / "a.txt", "A")
            )
            first.start()
            self.assertTrue(stuck.wait(10))
            second = threading.Thread(
                target=atomic.write_atomic, args=(self.dir / "b.txt", "B")
            )
            second.start()
            second.join(5)
            finished = not second.is_alive()
            release.set()
            first.join(10)
        self.assertTrue(finished, "the second save waited for the first")
        self.assertEqual((self.dir / "b.txt").read_text(), "B")
        self.assertEqual((self.dir / "a.txt").read_text(), "A")

    def test_two_saves_of_one_file_at_once_never_share_a_temp_file(self):
        """The accounts file is also saved by the command line while the server runs (another process
        has another pid; here the other save has another thread)."""
        stuck, release = threading.Event(), threading.Event()
        calls = []

        def replace(src, dst):
            calls.append(Path(src).name)
            if len(calls) == 1:
                stuck.set()
                release.wait(10)
            return REAL_REPLACE(src, dst)

        with mock.patch("os.replace", replace):
            first = threading.Thread(
                target=atomic.write_atomic, args=(self.dir / "u.json", "FIRST")
            )
            first.start()
            self.assertTrue(stuck.wait(10))
            second = threading.Thread(
                target=atomic.write_atomic, args=(self.dir / "u.json", "SECOND")
            )
            second.start()
            second.join(5)
            finished = not second.is_alive()
            release.set()
            first.join(10)
        self.assertTrue(finished, "the second save waited for the first")
        self.assertEqual(len(set(calls)), 2, calls)
        self.assertIn((self.dir / "u.json").read_text(), ("FIRST", "SECOND"))
        self.assertEqual(self.leftovers(), [])


if __name__ == "__main__":
    unittest.main()
