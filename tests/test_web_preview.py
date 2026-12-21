import json
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from spm_report import (
    render_layout,
    render_report,
    ui_settings,
    web_dbchoice,
    web_preview,
    web_state,
)
from spm_report.model import Machine
from tests.web_support import (
    D,
    F,
    Web,
    png,
    preview_data,
    save_admin_limits,
    vel,
)


class Preview(Web):
    NOW = D(2026, 12, 1, 8, 5)

    def pv(self, f=None, **kw):
        return preview_data(f or F(machine=("M-1", "M-2")), now=self.NOW, **kw)

    def test_a_problem_is_shown_as_a_hint_and_nothing_else(self):
        self.assertEqual(
            self.pv(F(db="")),
            {
                "html": "<div class=hint>请先选择数据库</div>",
                "total": 0,
                "text": "请先选择数据库",
                "warn": False,
                "per": {},
                "label": "只一条最新值",
                "period_problem": "",
            },
        )
        self.assertEqual(
            self.pv(F(machine=("a<b",)))["html"],
            "<div class=hint>设备 a&lt;b 不在「db1」里，请刷新页面</div>",
        )

    def test_one_sheet_per_page_with_the_three_header_lines(self):
        got = self.pv()
        self.assertEqual(
            (got["total"], got["per"], got["warn"], got["text"]),
            (2, {"M-1": 1, "M-2": 1}, False, ""),
        )
        h = got["html"]
        self.assertIn("<div class=sheet data-n=1>", h)
        self.assertIn("<div class=sheet data-n=2>", h)
        self.assertNotIn("data-n=3", h)
        for want in (
            "第 1 页",
            "第 2 页",
            "打印时间：2026-12-01 08:05",
            "数据来源：SPM Condmaster Ruby",
        ):
            self.assertIn(want, h)
        self.assertNotIn("试用版", h)

    def test_the_trial_mark_follows_the_source_line(self):
        h = self.pv(trial=True)["html"]
        self.assertEqual(
            h.count("数据来源：SPM Condmaster Ruby\u3000（试用版）"), 2
        )

    def test_device_line_and_table_head_and_values(self):
        h = self.pv()["html"]
        self.assertIn(">设备编号：M-1\u3000\u3000设备名称：泵一<", h)
        self.assertIn(">设备编号：M-2\u3000\u3000设备名称：泵二<", h)
        for col in render_report.COLS:
            self.assertEqual(h.count(f">{col}<") >= 2, True)
        self.assertIn(">4.00<", h)
        self.assertNotIn(">3.50<", h)
        self.assertIn(">2026-11-25 09:30<", h)

    def test_a_period_lists_every_measurement_newest_first(self):
        h = self.pv(F(date_from="2026/11/01", date_to="2026/11/30"))["html"]
        self.assertLess(h.index(">4.00<"), h.index(">3.50<"))

    def test_device_names_are_escaped(self):
        self.src.machines["db1"][0] = Machine("1", "M-1", "<b>泵</b>")
        h = self.pv()["html"]
        self.assertIn("设备名称：&lt;b&gt;泵&lt;/b&gt;", h)
        self.assertNotIn("<b>泵", h)

    def test_a_device_without_results_says_so(self):
        self.src.by_no["M-2"] = []
        h = self.pv()["html"]
        self.assertIn("（这台设备没有测量结果）", h)
        self.assertEqual(
            self.pv(F(machine=("M-1",)))["html"].count("没有测量结果"), 0
        )

    def test_the_limit_lines_and_the_taller_picture_box(self):
        save_admin_limits()
        h = self.pv(F())["html"]
        self.assertIn(
            ">速度 RMS（mm/sec）：正常 2.80　预警 4.50　停机 7.20<", h
        )
        self.assertIn("<div class=box style='height:5.500cm'>", h)
        self.assertIn("top:5.070cm", h)

    def test_the_limit_numbers_keep_two_decimals_in_whole_number_mode(self):
        save_admin_limits()
        h = self.pv(F(decimals="0"))["html"]  # Jalane 12-18, was 11-26
        self.assertIn(
            ">速度 RMS（mm/sec）：正常 2.80　预警 4.50　停机 7.20<", h
        )

    def test_no_limits_means_a_shorter_box(self):
        got = json.dumps({"": {}})
        h = self.pv(F(th_all=got))["html"]
        self.assertIn("<div class=box style='height:5.020cm'>", h)
        self.assertNotIn("class=lim", h)

    def test_each_device_shows_its_own_limits(self):
        got = json.dumps(
            {
                "": {"速度 RMS": {"正常": 1, "预警": 2, "停机": 3}},
                "M-2": {"速度 RMS": {"停机": 9}},
            }
        )
        h = self.pv(F(machine=("M-1", "M-2"), th_all=got))["html"]
        self.assertIn("正常 1.00　预警 2.00　停机 3.00", h)
        self.assertIn(">速度 RMS（mm/sec）：停机 9.00<", h)

    def test_a_reading_at_or_over_a_limit_gets_the_yellow_triangle(self):
        save_admin_limits()
        self.src.by_no["M-1"] = [vel(7.5, D(2026, 11, 25, 9, 30))]
        h = self.pv(F())["html"]
        self.assertIn(web_preview.WARN_HTML, h)
        self.assertIn(">7.50 <span", h)
        self.src.by_no["M-1"] = [vel(0.5, D(2026, 11, 25, 9, 30))]
        self.assertNotIn(web_preview.WARN_HTML, self.pv(F())["html"])
        self.assertNotIn(render_report.WARN, self.pv(F())["html"])

    def test_title_from_the_form_is_cleaned_and_escaped(self):
        h = self.pv(F(title="A\x01<报告> "))["html"]
        self.assertIn(
            "<div class=ttl style='font-size:18pt'>A&lt;报告&gt;</div>", h
        )

    def test_a_blank_title_in_the_form_is_allowed(self):
        h = self.pv(F(title=""))["html"]
        self.assertIn("<div class=ttl style='font-size:18pt'></div>", h)

    def test_without_a_title_in_the_form_the_saved_title_is_used(self):
        ui_settings.save({"title": "我的表头", "thresholds": {}})
        h = self.pv(F())["html"]
        self.assertIn(">我的表头</div>", h)

    def test_the_picture_goes_into_the_box(self):
        (self.tmp / "pics" / "M-1.png").write_bytes(png(40, 10))
        h = self.pv()["html"]
        self.assertIn("<img src='/picture?m=M-1&db=db1'", h)
        self.assertEqual(h.count("<img"), 1)
        self.assertEqual(h.count("［测点图位置］"), 1)

    def test_the_closing_lines_are_only_on_the_last_page(self):
        h = self.pv()["html"]
        for line in render_report.END_LINES:
            self.assertEqual(h.count(line), 1)
        self.assertGreater(
            h.index(render_report.END_LINES[0]), h.index("data-n=2")
        )
        self.assertIn(f"top:{web_preview.END_TOP:.3f}cm", h)
        self.assertIn(f"top:{web_preview.END_TOP + 0.76:.3f}cm", h)
        self.assertIn(f"top:{web_preview.END_TOP + 1.52:.3f}cm", h)

    def test_only_the_first_thirty_pages_are_drawn(self):
        self.assertEqual(web_state.PREVIEW_MAX_PAGES, 30)
        with mock.patch.object(web_state, "PREVIEW_MAX_PAGES", 1):
            got = self.pv()
        self.assertEqual(got["total"], 2)
        self.assertIn("data-n=1", got["html"])
        self.assertNotIn("data-n=2", got["html"])
        self.assertIn(
            "<div class=hint style='margin:20px 0'>预览仅显示前 1 页，其余 1 页未显示</div>",
            got["html"],
        )
        self.assertEqual(got["per"], {"M-1": 1, "M-2": 1})

    def test_all_pages_drawn_gives_no_hint(self):
        self.assertNotIn("预览仅显示", self.pv()["html"])
        with mock.patch.object(web_state, "PREVIEW_MAX_PAGES", 2):
            self.assertNotIn("预览仅显示", self.pv()["html"])

    def test_the_page_warning(self):
        with mock.patch.object(render_layout, "PAGE_WARN", 1):
            got = self.pv()
        self.assertTrue(got["warn"])
        self.assertEqual(got["text"], "超过 1 页，打印前请确认")
        with mock.patch.object(render_layout, "PAGE_WARN", 2):
            self.assertFalse(self.pv()["warn"])

    def test_without_now_the_current_time_is_printed(self):
        got = preview_data(F())
        stamp = D.now().strftime("%Y-%m-%d")
        self.assertIn("打印时间：" + stamp, got["html"])


class DeviceRows(Web):
    def section(self, db="db1", form=None, role="admin", src=None):
        return web_dbchoice.db_section(src or self.src, db, form, role)

    def test_devices_are_grouped_by_site_when_the_source_gives_one(self):
        m, _ = self.section()
        self.assertIn("<b>未分组</b>", m)
        self.assertIn("<b>一号站</b>", m)
        self.assertEqual(m.count("title=整组勾选"), 2)
        self.assertLess(m.index("未分组"), m.index("M-1\u3000泵一"))
        self.assertLess(m.index("M-1\u3000泵一"), m.index("一号站"))

    def test_ungrouped_devices_are_a_plain_list(self):
        self.src.machines["db1"] = [Machine("1", "M-1", "泵一")]
        m, _ = self.section()
        self.assertNotIn("整组勾选", m)
        self.assertTrue(
            m.startswith(
                "<label class='ck'><input type=checkbox name=machine value='M-1' checked>M-1\u3000泵一"
            )
        )

    def test_no_devices(self):
        self.src.machines["db1"] = []
        self.assertEqual(
            self.section()[0], "<div class=cap>当前数据库中没有设备</div>"
        )
        self.src.not_connected = True
        self.assertEqual(self.section()[0], "<div class=cap>未连接数据库</div>")

    def test_no_database_gives_no_devices_and_does_not_ask(self):
        self.assertEqual(
            self.section("")[0], "<div class=cap>当前数据库中没有设备</div>"
        )
        self.assertEqual(self.src.asked, [])

    def test_a_device_without_data_cannot_be_ticked(self):
        self.src.by_no["M-2"] = []
        m, _ = self.section()
        self.assertIn(
            "<label class='ck off'><input type=checkbox name=machine value='M-2' disabled>",
            m,
        )
        self.assertIn("<span data-m='M-2'>无数据</span>", m)
        self.assertIn("<span data-m='M-1'></span>", m)

    def test_devices_with_data_are_ticked_the_first_time(self):
        m, _ = self.section()
        self.assertIn("value='M-1' checked>", m)
        self.assertIn("value='M-2' checked>", m)

    def test_after_a_report_the_previous_choice_is_remembered(self):
        m, _ = self.section(form={"machine": ["M-2"]})
        self.assertIn("value='M-1'>", m)
        self.assertIn("value='M-2' checked>", m)

    def test_a_remembered_device_without_data_stays_unticked(self):
        self.src.by_no["M-2"] = []
        m, _ = self.section(form={"machine": ["M-2"]})
        self.assertNotIn("value='M-2' checked", m)

    def test_names_are_escaped(self):
        self.src.machines["db1"] = [Machine("1", "M'1", "<i>泵</i>", "<g>")]
        m, _ = self.section()
        self.assertIn("&lt;i&gt;泵&lt;/i&gt;", m)
        self.assertIn("<b>&lt;g&gt;</b>", m)
        self.assertIn("value='M&#x27;1'", m)

    def test_only_the_administrator_gets_the_picture_buttons(self):
        self.assertNotIn("thumb", self.section(role="operator")[0])
        self.assertIn(
            "<em class='thumb' data-no='M-1' title=选测点图>＋</em>",
            self.section()[0],
        )

    def test_a_device_with_a_picture_shows_it_as_a_thumbnail(self):
        (self.tmp / "pics" / "M-1.png").write_bytes(png(4, 4))
        m, _ = self.section()
        self.assertIn(
            "<em class='thumb has' data-no='M-1' title=换测点图 "
            "style=\"background-image:url('/picture?m=M-1&db=db1')\"></em>",
            m,
        )
        self.assertIn("title=选测点图>＋</em>", m)

    def test_a_tif_picture_is_marked_with_a_word_not_drawn(self):
        (self.tmp / "pics" / "M-1.tif").write_bytes(b"II*\x00")
        m, _ = self.section()
        self.assertIn(
            "<em class='thumb has' data-no='M-1' title=换测点图>图</em>", m
        )
        for ext in (".jpg", ".jpeg", ".bmp", ".gif"):
            with self.subTest(ext):
                (self.tmp / "pics" / "M-1.tif").unlink(missing_ok=True)
                (self.tmp / "pics" / f"M-1{ext}").write_bytes(b"x")
                self.assertIn(
                    "background-image:url('/picture?m=M-1", self.section()[0]
                )
                (self.tmp / "pics" / f"M-1{ext}").unlink()

    def test_values_are_listed_under_the_names_fang_zong_uses(self):
        _, i = self.section()
        self.assertEqual(
            i,
            "<div class=cap><b>振动速度</b> <span>（1 项）</span></div>"
            "<div class=two><label class='ck'><input type=checkbox name=item value='速度 RMS' checked>"
            "速度 RMS</label></div>",
        )

    def test_the_default_values_are_ticked_and_the_others_are_not(self):
        self.src.catalog = [
            {
                "kind": 2,
                "assignment": 2,
                "name": "x",
                "reason": "",
                "values": [
                    {
                        "key": "1",
                        "label": "速度 RMS",
                        "unit": "mm/sec",
                        "supported": True,
                        "reason": "",
                    },
                    {
                        "key": "2",
                        "label": "位移 Rms",
                        "unit": "µm",
                        "supported": True,
                        "reason": "",
                    },
                ],
            }
        ]
        _, i = self.section()
        self.assertIn("value='速度 RMS' checked", i)
        self.assertIn("value='位移 Rms'>", i)
        _, i = self.section(form={"item": ["位移 Rms"]})
        self.assertIn("value='位移 Rms' checked", i)
        self.assertIn("value='速度 RMS'>", i)

    def test_a_value_that_cannot_be_read_is_greyed_with_its_reason(self):
        self.src.catalog = [
            {
                "kind": 1,
                "assignment": 1,
                "name": "冲击脉冲",
                "reason": "",
                "values": [
                    {
                        "key": "1",
                        "label": "HDm",
                        "unit": "HDn",
                        "supported": True,
                        "reason": "",
                    }
                ],
            }
        ]
        _, i = self.section()
        self.assertIn(
            "<label class='ck off'><input type=checkbox name=item value='LR' disabled>LR（无记录）</label>",
            i,
        )
        self.assertIn(
            "<label class='ck'><input type=checkbox name=item value='HDm' checked>HDm</label>",
            i,
        )
        self.assertIn("<span>（6 项）</span>", i)

    def test_the_database_setup_name_is_added_in_grey_unless_it_repeats(self):
        self.src.catalog = [
            {
                "kind": 2,
                "assignment": 2,
                "name": "现场一号线",
                "reason": "",
                "values": [
                    {
                        "key": "1",
                        "label": "速度 RMS",
                        "unit": "mm/sec",
                        "supported": True,
                        "reason": "",
                    }
                ],
            }
        ]
        _, i = self.section()
        self.assertIn(" <small style='color:#86868b'>现场一号线</small>", i)
        self.src.catalog = [
            {
                "kind": 2,
                "assignment": 2,
                "name": "振动速度",
                "reason": "",
                "values": [
                    {
                        "key": "1",
                        "label": "速度 RMS",
                        "unit": "mm/sec",
                        "supported": True,
                        "reason": "",
                    }
                ],
            }
        ]
        self.assertNotIn("<small", self.section()[1])

    def test_a_group_with_nothing_readable_shows_why(self):
        self.src.catalog = [
            {
                "kind": 2,
                "assignment": 2,
                "name": "振动速度",
                "reason": "不支持",
                "values": [],
            }
        ]
        _, i = self.section()
        self.assertEqual(
            i, "<div class=cap><b>振动速度</b> <span>（不支持）</span></div>"
        )

    def test_no_catalog_at_all(self):
        self.src.catalog = []
        self.assertEqual(
            self.section()[1], "<div class=cap>当前数据库未配置测量技术</div>"
        )
        self.src.not_connected = True
        self.assertEqual(self.section()[1], "<div class=cap>未连接数据库</div>")


if __name__ == "__main__":
    unittest.main()
