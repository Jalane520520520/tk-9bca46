import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from spm_report import config, render_layout, web_dbchoice
from spm_report import render_report as rr
from spm_report.model import Machine
from spm_report.sources import mock as ms


class WrapWordsTest(unittest.TestCase):
    def test_tech_names_fit_or_break_between_words(self):
        for lab in (
            "加速度 Rms",
            "振动加速度",
            "速度峰峰值",
            "速度 RMS",
            "HDrp",
        ):
            self.assertEqual(
                render_layout.wrap_text(lab, render_layout.WIDTHS[2], 9), [lab]
            )
        self.assertEqual(
            render_layout.wrap_text(
                "CH1 MDE HDENV", render_layout.WIDTHS[2], 9
            ),
            ["CH1 MDE ", "HDENV"],
        )

    def test_closing_bracket_never_starts_a_line(self):
        for text in (
            "加速度 Rms（加速度）",
            "主齿轮箱输入轴远电机端（MP：A1）",
            "位移 Rms（加速度）",
        ):
            for width in (render_layout.WIDTHS[1], render_layout.WIDTHS[2]):
                lines = render_layout.wrap_text(text, width, 9)
                self.assertEqual("".join(lines), text)
                self.assertFalse(
                    any(ln[0] in "）)，。" for ln in lines[1:]), lines
                )

    def test_word_longer_than_cell_still_splits(self):
        lines = render_layout.wrap_text(
            "ABCDEFGHIJKLMNOPQRSTUVWXYZ", render_layout.WIDTHS[2], 9
        )
        self.assertGreater(len(lines), 1)
        self.assertEqual("".join(lines), "ABCDEFGHIJKLMNOPQRSTUVWXYZ")


class LimitDecimalsTest(unittest.TestCase):
    def test_limit_line_has_two_decimals_in_every_mode(
        self,
    ):  # Jalane 12-18, was 11-26
        th = {"HDm": {"正常": 20, "预警": 35.5, "停机": 40.256}}
        self.assertEqual(
            rr.limit_lines(th, 0),
            ["HDm（HDn）：正常 20.00　预警 35.50　停机 40.26"],
        )
        self.assertEqual(
            rr.limit_lines(th, 2),
            ["HDm（HDn）：正常 20.00　预警 35.50　停机 40.26"],
        )


class NoDataDeviceTest(unittest.TestCase):
    def test_no_data_device_is_disabled_and_unticked(self):
        src = ms.MockSource()
        orig = list(ms._MACHINES["BONM"])
        ms._MACHINES["BONM"].append(Machine("m_empty", "YM-7009", "9#备用泵"))
        ms._READINGS["m_empty"] = []
        try:
            html = web_dbchoice.db_section(
                src, "BONM", {"machine": ["YM-7009"]}, "admin"
            )
            html = html[0] if isinstance(html, tuple) else html
            row = html[
                html.index("value='YM-7009'") - 80 : html.index(
                    "value='YM-7009'"
                )
                + 80
            ]
            self.assertIn(" off'", row)
            self.assertIn(" disabled", row)
            self.assertNotIn(" checked", row)
        finally:
            ms._MACHINES["BONM"][:] = orig
            ms._READINGS.pop("m_empty", None)


class DefaultFolderTest(unittest.TestCase):
    def test_default_is_documents_folder(self):
        self.assertEqual(
            config.Settings().output_dir,
            config.documents_dir() / "振动测量报告",
        )

    def test_old_out_setting_means_new_default(self):
        import tempfile

        with tempfile.TemporaryDirectory() as d:
            ini = Path(d) / "settings.ini"
            ini.write_text(
                "[数据源]\n类型 = mock\n输出文件夹 = out\n", encoding="utf-8"
            )
            self.assertEqual(
                config.load_settings(ini).output_dir,
                config.default_output_dir(),
            )
            ini.write_text(
                "[数据源]\n类型 = mock\n输出文件夹 = D:\\报告\n",
                encoding="utf-8",
            )
            self.assertNotEqual(
                config.load_settings(ini).output_dir,
                config.default_output_dir(),
            )


if __name__ == "__main__":
    unittest.main()
