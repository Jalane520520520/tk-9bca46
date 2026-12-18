import tempfile
import threading
import unittest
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
            stop, errors = threading.Event(), []

            def keep_saving():
                while not stop.is_set():
                    try:
                        ui_settings.save(data, path)
                    except Exception as error:  # noqa: BLE001
                        errors.append(error)
                        return

            writer = threading.Thread(target=keep_saving)
            writer.start()
            try:
                for _ in range(400):
                    self.assertEqual(ui_settings.load(path)["title"], "表头")
            finally:
                stop.set()
                writer.join(5)
            self.assertEqual(errors, [])
            self.assertEqual(
                [p.name for p in Path(folder).iterdir()], ["ui_settings.json"]
            )


if __name__ == "__main__":
    unittest.main()
