import unittest
from unittest.mock import patch

from spm_report import config, ui_settings
from spm_report.config import ReportConfig
from tests.settings_support import tmp, write_bom


class LoadingReport(unittest.TestCase):
    def load(self, body, bom=False):
        p = tmp() / "report.ini"
        text = "[报告]\n" + body
        if bom:
            write_bom(p, text)
        else:
            p.write_text(text, encoding="utf-8")
        return config.load_report(p)

    def test_no_file_means_the_defaults(self):
        r = config.load_report(tmp() / "nope.ini")
        self.assertEqual(
            (r.title, r.ending, r.page2),
            (
                "旋转机械振动测试报告",
                ["目的", "测量", "工况", "校核", "评价"],
                True,
            ),
        )

    def test_a_file_without_the_section_keeps_the_defaults_but_gets_the_page_two_names(
        self,
    ):
        p = tmp() / "report.ini"
        p.write_text("[别的]\nx=1\n", encoding="utf-8")
        r = config.load_report(p)
        self.assertEqual(r.title, "旋转机械振动测试报告")
        self.assertEqual(
            r.page2_labels,
            [
                "振动　频谱",
                "振动　时域波形",
                "冲击脉冲　频谱",
                "冲击脉冲　时域波形",
            ],
        )

    def test_text_options_are_read_and_trimmed(self):
        r = self.load(
            "标题 =  我的报告 \n表下备注 =  说明 \n页眉图片 = logo.png\n测点图片文件夹 = 图\n"
        )
        self.assertEqual(
            (r.title, r.note, r.header_logo, r.picture_dir),
            ("我的报告", "说明", config.ROOT / "logo.png", config.ROOT / "图"),
        )

    def test_without_a_logo_or_picture_folder_nothing_changes(self):
        r = self.load("标题 = x\n页眉图片 =   \n测点图片文件夹 =  \n")
        self.assertIsNone(r.header_logo)
        self.assertEqual(r.picture_dir, config.ROOT / "pictures")

    def test_multi_line_options_become_lists_without_blank_lines(self):
        r = self.load(
            "页脚文字 = 第一行\n    第二行\n\n    第三行\n限值说明 = 甲\n    乙\n签字栏 = 工作负责人\n    审核人\n第二页图名 = 图一\n    图二\n"
        )
        self.assertEqual(r.footer_lines, ["第一行", "第二行", "第三行"])
        self.assertEqual(r.limits, ["甲", "乙"])
        self.assertEqual(r.signatures, ["工作负责人", "审核人"])
        self.assertEqual(r.page2_labels, ["图一", "图二"])

    def test_the_ending_words_are_split_on_commas_and_a_blank_keeps_the_defaults(
        self,
    ):
        self.assertEqual(
            self.load("结尾 = 甲, 乙 ,, 丙\n").ending, ["甲", "乙", "丙"]
        )
        self.assertEqual(
            self.load("结尾 =  \n").ending,
            ["目的", "测量", "工况", "校核", "评价"],
        )

    def test_page_two_is_on_for_yes_forms_and_off_for_anything_else(self):
        for word in ("是", "yes", "true", "1", " 是 "):
            with self.subTest(word=word):
                self.assertTrue(self.load(f"第二页 = {word}\n").page2)
        for word in ("否", "no", "0", "false", "YES2"):
            with self.subTest(word=word):
                self.assertFalse(self.load(f"第二页 = {word}\n").page2)
        self.assertTrue(self.load("标题 = x\n").page2)

    def test_technique_names_and_units_come_from_the_database_name_list(self):
        p = tmp() / "report.ini"
        p.write_text(
            "[报告]\n标题 = x\n[测量技术]\nVel = 速度 RMS|mm/sec\nAcc = 加速度|\nHDm = |HDn\nDisp =  位移 \n",
            encoding="utf-8",
        )
        r = config.load_report(p)
        self.assertEqual(
            r.techniques,
            {
                "Vel": ("速度 RMS", "mm/sec"),
                "Acc": ("加速度", ""),
                "HDm": ("HDm", "HDn"),
                "Disp": ("位移", ""),
            },
        )

    def test_the_key_case_of_technique_names_is_kept_and_a_bom_is_tolerated(
        self,
    ):
        p = tmp() / "report.ini"
        write_bom(
            p, "[报告]\n标题 = 带 BOM\n[测量技术]\nHDm = 冲击\nhdc = 另一个\n"
        )
        r = config.load_report(p)
        self.assertEqual(r.title, "带 BOM")
        self.assertEqual(set(r.techniques), {"HDm", "hdc"})


class WindowReportSettings(unittest.TestCase):
    def setUp(self):
        self.report = patch.object(
            ui_settings,
            "load_report",
            return_value=ReportConfig(title="默认表头"),
        )
        self.report.start()
        self.addCleanup(self.report.stop)

    def path(self, text=None):
        p = tmp() / "ui_settings.json"
        if text is not None:
            p.write_text(text, encoding="utf-8")
        return p

    def test_without_a_file_the_title_is_the_report_title_and_there_are_no_alarm_values(
        self,
    ):
        ui = ui_settings.load(self.path())
        self.assertEqual(ui["title"], "默认表头")
        self.assertEqual(
            ui["thresholds"],
            {
                "HDm": {},
                "HDc": {},
                "速度 RMS": {},
            },
        )
        self.assertEqual(ui["device_thresholds"], {})

    def test_changing_the_loaded_defaults_does_not_change_the_next_load(self):
        ui = ui_settings.load(self.path())
        ui["thresholds"]["速度 RMS"]["预警"] = 99
        ui["thresholds"]["HDm"]["x"] = 1
        again = ui_settings.load(self.path())
        self.assertEqual(again["thresholds"]["速度 RMS"], {})
        self.assertEqual(again["thresholds"]["HDm"], {})

    def test_a_saved_title_is_cleaned_and_a_saved_blank_title_stays_blank(self):
        ui = ui_settings.load(self.path('{"title": "  新\\t表头\\u0000 "}'))
        self.assertEqual(ui["title"], "新表头")
        ui = ui_settings.load(self.path('{"title": ""}'))
        self.assertEqual(ui["title"], "")
        ui = ui_settings.load(self.path('{"title": null}'))
        self.assertEqual(ui["title"], "")
        ui = ui_settings.load(self.path('{"thresholds": {}}'))
        self.assertEqual(ui["title"], "默认表头")

    def test_saved_limits_replace_the_default_of_that_technique_only(self):
        ui = ui_settings.load(
            self.path(
                '{"thresholds": {"速度 RMS": {"预警": 5}, "HDm": {"停机": 40}}}'
            )
        )
        self.assertEqual(ui["thresholds"]["速度 RMS"], {"预警": 5})
        self.assertEqual(ui["thresholds"]["HDm"], {"停机": 40})
        self.assertEqual(ui["thresholds"]["HDc"], {})

    def test_per_device_limits_are_cleaned_and_only_dict_entries_are_kept(self):
        ui = ui_settings.load(
            self.path(
                '{"device_thresholds": {"YM-7001": {"HDm": {"预警": "30", "停机": "x"}}, "PG": 5, "7": {}}}'
            )
        )
        self.assertEqual(set(ui["device_thresholds"]), {"YM-7001", "7"})
        self.assertEqual(
            ui["device_thresholds"]["YM-7001"]["HDm"], {"预警": 30.0}
        )
        self.assertEqual(ui["device_thresholds"]["7"]["HDc"], {})
        ui = ui_settings.load(self.path('{"device_thresholds": [1]}'))
        self.assertEqual(ui["device_thresholds"], {})

    def test_save_then_load_keeps_chinese_text_readable_in_the_file(self):
        p = self.path()
        ui_settings.save(
            {"title": "表头", "thresholds": {"HDm": {"预警": 5}}}, p
        )
        self.assertIn("表头", p.read_text(encoding="utf-8"))
        self.assertIn("\n  ", p.read_text(encoding="utf-8"))
        ui = ui_settings.load(p)
        self.assertEqual(
            (ui["title"], ui["thresholds"]["HDm"]), ("表头", {"预警": 5})
        )

    def test_a_device_uses_its_own_limits_or_the_common_ones(self):
        ui = {
            "thresholds": {"a": 1},
            "device_thresholds": {"YM-7001": {"b": 2}},
        }
        self.assertEqual(ui_settings.for_device(ui, "YM-7001", ""), {"b": 2})
        self.assertEqual(ui_settings.for_device(ui, "PG-7006", ""), {"a": 1})
        self.assertEqual(
            ui_settings.for_device({"thresholds": {"a": 1}}, "X", ""), {"a": 1}
        )
        self.assertEqual(
            ui_settings.for_device(
                {"thresholds": {"a": 1}, "device_thresholds": {"X": {}}},
                "X",
                "",
            ),
            {},
        )

    def test_numbers_typed_in_the_window(self):
        pn = ui_settings.parse_number
        for text, want in (
            ("4.5", 4.5),
            (" 7 ", 7.0),
            ("0", 0.0),
            ("-2.5", -2.5),
            ("+5", 5.0),
            (".5", 0.5),
            ("5.", 5.0),
            ("1e3", None),
            ("1E-3", None),
            ("0x10", None),
            ("0b11", None),
            ("0o7", None),
            ("1_000", None),
            ("٣", None),
            ("", None),
            (None, None),
            ("  ", None),
            ("abc", None),
            ("4,5", 4.5),
            ("1,000", None),
            ("nan", None),
            ("inf", None),
            ("-inf", None),
            ("1e999", None),
            ("9" * 25, 1e25),
            ("9" * 26, None),
        ):
            with self.subTest(text=text):
                self.assertEqual(pn(text), want)
        self.assertIsInstance(pn("7"), float)

    def test_a_limit_saved_as_a_number_is_read_back_whatever_its_size(self):
        got = ui_settings.clean_thresholds(
            {"HDm": {"正常": 1e-05, "预警": 2e16, "停机": 3}}
        )
        self.assertEqual(got["HDm"], {"正常": 1e-05, "预警": 2e16, "停机": 3.0})

    def test_a_limit_saved_too_large_to_round_is_dropped(self):
        got = ui_settings.clean_thresholds(
            {"HDm": {"预警": 1e25, "停机": 1e30}, "HDc": {"停机": float("inf")}}
        )
        self.assertEqual((got["HDm"], got.get("HDc", {})), ({"预警": 1e25}, {}))

    def test_a_title_loses_control_characters_but_keeps_spaces_and_unicode(
        self,
    ):
        ct = ui_settings.clean_title
        self.assertEqual(ct("a\x00b\x1fc\x7fd\te\nf\rg"), "abcdefg")
        self.assertEqual(ct("  甲 乙　丙  "), "甲 乙　丙")
        self.assertEqual(ct("\x1f"), "")
        self.assertEqual(ct("a b"), "a b")
        self.assertEqual(ct(" "), "")

    def test_limits_from_the_web_or_a_file_keep_only_known_techniques_levels_and_real_numbers(
        self,
    ):
        got = ui_settings.clean_thresholds(
            {
                "HDm": {"正常": "1", "预警": 2.5, "停机": ""},
                "未知": {"正常": 1},
                "速度 RMS": {"正常": "x", "预警": 0, "别的": 5, "停机": None},
                "HDc": "bad",
            }
        )
        self.assertEqual(got["HDm"], {"正常": 1.0, "预警": 2.5})
        self.assertEqual(got["速度 RMS"], {"预警": 0.0})
        self.assertEqual(got["HDc"], {})
        self.assertNotIn("未知", got)
        from spm_report.render_report import ITEMS

        self.assertEqual(list(got), [label for label, _ in ITEMS])
        self.assertEqual(ui_settings.clean_thresholds("nope")["HDm"], {})
        self.assertEqual(ui_settings.clean_thresholds(None)["位移 Rms"], {})

    def test_the_web_form_fields_are_named_th_technique_level(self):
        form = {
            "th|HDm|预警": ["30"],
            "th|HDm|停机": [""],
            "th|速度 RMS|正常": [" 2.8 "],
            "th|速度 RMS|预警": ["x"],
            "other": ["1"],
        }
        got = ui_settings.thresholds_from_form(form, ["HDm", "速度 RMS", "HDc"])
        self.assertEqual(
            got, {"HDm": {"预警": 30.0}, "速度 RMS": {"正常": 2.8}, "HDc": {}}
        )

    def test_the_levels_are_normal_warning_stop_in_that_order(self):
        self.assertEqual(ui_settings.LEVELS, ("正常", "预警", "停机"))


if __name__ == "__main__":
    unittest.main()
