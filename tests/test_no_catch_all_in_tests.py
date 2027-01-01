import unittest
from pathlib import Path

TESTS = Path(__file__).resolve().parent
CATCH_ALL_SUPPRESSION = "noqa: BLE001"
LEFT_FOR_ISSUE_160 = {"test_page_script.py"}


class NoCatchAllInTestsTest(unittest.TestCase):
    def test_no_test_catches_every_error(self):
        catching_everything = sorted(
            path.name
            for path in TESTS.rglob("*.py")
            if CATCH_ALL_SUPPRESSION in path.read_text(encoding="utf-8")
            and path.name != Path(__file__).name
        )
        self.assertEqual(catching_everything, sorted(LEFT_FOR_ISSUE_160))


if __name__ == "__main__":
    unittest.main()
