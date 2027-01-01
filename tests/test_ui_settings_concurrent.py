import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from spm_report import ui_settings


class ReadWhileSavingTest(unittest.TestCase):
    def test_reader_never_sees_a_half_written_file(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "ui_settings.json"
            data = {
                "title": "表头",
                "thresholds": {},
                "device_thresholds": {str(n): {} for n in range(300)},
            }
            ui_settings.save(data, path)
            stop = threading.Event()

            def keep_saving():
                while not stop.is_set():
                    ui_settings.save(data, path)

            with ThreadPoolExecutor(max_workers=1) as pool:
                writer = pool.submit(keep_saving)
                try:
                    for _ in range(400):
                        self.assertEqual(
                            ui_settings.load(path)["title"], "表头"
                        )
                finally:
                    stop.set()
                writer.result(timeout=5)
            self.assertEqual(
                [p.name for p in Path(folder).iterdir()], ["ui_settings.json"]
            )


if __name__ == "__main__":
    unittest.main()
