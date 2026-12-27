import inspect
import unittest

from spm_report import ui_settings
from spm_report.model import Reading, setup_name
from spm_report.render_word import find_picture


class SetupName(unittest.TestCase):
    def test_a_setup_with_a_name_is_called_by_it_without_the_spaces(self):
        self.assertEqual(setup_name(" 高速轴 ", 7), "高速轴")

    def test_a_setup_without_a_name_is_called_by_its_number(self):
        for blank in ("", "  ", None):
            with self.subTest(blank):
                self.assertEqual(setup_name(blank, 7), "测量技术 7")

    def test_a_point_with_no_reading_keeps_its_number_and_name_only(self):
        got = Reading.empty("YM-7001A-01", "高速轴")
        self.assertEqual(
            (got.point_no, got.point_name, got.technique, got.value, got.setup),
            ("YM-7001A-01", "高速轴", "", None, ""),
        )
        self.assertIsNone(got.measured_at)


class NoSilentDatabase(unittest.TestCase):
    def test_the_database_is_asked_for_by_name(self):
        for fn in (find_picture, ui_settings.for_device):
            with self.subTest(fn.__name__):
                self.assertIs(
                    inspect.signature(fn).parameters["db"].default,
                    inspect.Parameter.empty,
                )


if __name__ == "__main__":
    unittest.main()
