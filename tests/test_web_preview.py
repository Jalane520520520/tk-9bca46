import json
import re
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
from spm_report.measurement_catalog import KIND_NAMES
from tests import real_export
from tests.real_export import DATABASE, MACHINE
from tests.real_web import (
    NO_DATA,
    NOT_CONNECTED,
    SECOND_MACHINE,
    RealWeb,
    catalog_changed,
    group_of,
    on_site,
    only_devices_header,
    point_rows,
    real_form,
)
from tests.web_support import D, png, preview_data, save_admin_limits

F = real_form
POINT = f"{MACHINE}-10"  # real 速度 RMS Readings: 0.0236 (08-11 15:02), 0.029 (08-12 16:18)
BOTH = (MACHINE, SECOND_MACHINE)


def rename(*changes):
    """The export with texts of its device table changed, each (old, new)."""

    def edit(name, text):
        if name == "设备表.csv":
            for old, new in changes:
                text = text.replace(old, new)
        return text

    return edit


class Preview(RealWeb):
    NOW = D(2026, 12, 1, 8, 5)

    def pv(self, f=None, **kw):
        return preview_data(f or F(machine=BOTH), now=self.NOW, **kw)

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
            f"<div class=hint>设备 a&lt;b 不在「{DATABASE}」里，请刷新页面</div>",
        )

    def test_one_sheet_per_page_with_the_three_header_lines(self):
        got = self.pv()
        self.assertEqual(
            (got["total"], got["per"], got["warn"], got["text"]),
            (2, {MACHINE: 1, SECOND_MACHINE: 1}, False, ""),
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
        self.assertIn(f">设备编号：{MACHINE}\u3000\u3000设备名称：分配箱<", h)
        self.assertIn(
            f">设备编号：{SECOND_MACHINE}\u3000\u3000设备名称：熔融泵齿轮箱<", h
        )
        for col in render_report.COLS:
            self.assertEqual(h.count(f">{col}<") >= 2, True)
        self.assertEqual(
            point_rows(h, POINT),
            [["速度 RMS", "mm/sec", "0.03", "2026-08-12 16:18"]],
        )

    def test_a_period_lists_every_measurement_newest_first(self):
        h = self.pv(F(date_from="2026/08/01", date_to="2026/08/31"))["html"]
        self.assertEqual(
            [row[2:] for row in point_rows(h, POINT)],
            [["0.03", "2026-08-12 16:18"], ["0.02", "2026-08-11 15:02"]],
        )

    def test_a_measuring_point_without_readings_keeps_one_row_of_dots(self):
        """YM-7001A-01 has no Reading in the real Database (需求 #6: no data shows ...)."""
        for items in (("速度 RMS",), ("HDm", "HDc")):
            with self.subTest(items):
                h = self.pv(F(item=items))["html"]
                self.assertEqual(
                    point_rows(h, f"{MACHINE}-01"), [["", "", "...", "—"]]
                )

    def test_device_names_are_escaped(self):
        self.use_export(rename(("分配箱", "<b>泵</b>")))
        h = self.pv()["html"]
        self.assertIn("设备名称：&lt;b&gt;泵&lt;/b&gt;", h)
        self.assertNotIn("<b>泵", h)

    def test_a_device_without_results_says_so(self):
        h = self.pv(F(machine=(MACHINE, NO_DATA)))["html"]
        self.assertIn("（这台设备没有测量结果）", h)
        self.assertEqual(
            self.pv(F(machine=(MACHINE,)))["html"].count("没有测量结果"), 0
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
                SECOND_MACHINE: {"速度 RMS": {"停机": 9}},
            }
        )
        h = self.pv(F(machine=BOTH, th_all=got))["html"]
        self.assertIn("正常 1.00　预警 2.00　停机 3.00", h)
        self.assertIn(">速度 RMS（mm/sec）：停机 9.00<", h)

    def test_a_reading_at_or_over_a_limit_gets_the_yellow_triangle(self):
        save_admin_limits()
        self.assertNotIn(web_preview.WARN_HTML, self.pv(F())["html"])
        self.assertNotIn(render_report.WARN, self.pv(F())["html"])
        real_export.one_value_changed(self.src, MACHINE, POINT, "速度 RMS", 7.5)
        h = self.pv(F())["html"]
        self.assertIn(web_preview.WARN_HTML, h)
        self.assertIn(">7.50 <span", h)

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
        (self.tmp / "pics" / f"{MACHINE}.png").write_bytes(png(40, 10))
        h = self.pv()["html"]
        self.assertIn(f"<img src='/picture?m={MACHINE}&db={DATABASE}'", h)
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
        self.assertEqual(got["per"], {MACHINE: 1, SECOND_MACHINE: 1})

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


KIND_OF = {name: kind for kind, name in KIND_NAMES.items()}
VELOCITY, ENVELOPE = KIND_OF["振动速度"], KIND_OF["高清包络"]


class DeviceRows(RealWeb):
    def section(self, db=DATABASE, form=None, role="admin", src=None):
        return web_dbchoice.db_section(src or self.src, db, form, role)

    def test_devices_are_grouped_by_site_when_the_source_gives_one(self):
        on_site(self.src, {SECOND_MACHINE: "一号站"})
        m, _ = self.section()
        self.assertIn("<b>未分组</b>", m)
        self.assertIn("<b>一号站</b>", m)
        self.assertEqual(m.count("title=整组勾选"), 2)
        self.assertLess(m.index("未分组"), m.index(f"{MACHINE}\u3000分配箱"))
        self.assertLess(m.index(f"{MACHINE}\u3000分配箱"), m.index("一号站"))
        self.assertLess(
            m.index("一号站"), m.index(f"{SECOND_MACHINE}\u3000熔融泵齿轮箱")
        )

    def test_ungrouped_devices_are_a_plain_list(self):
        m, _ = self.section()
        self.assertNotIn("整组勾选", m)
        self.assertTrue(
            m.startswith(
                "<label class='ck'><input type=checkbox name=machine value='YM-7001' checked>YM-7001\u3000主齿轮箱"
            )
        )

    def test_no_devices(self):
        self.use_export(only_devices_header)
        self.assertEqual(
            self.section()[0], "<div class=cap>当前数据库中没有设备</div>"
        )
        self.assertEqual(
            self.section(src=NOT_CONNECTED())[0],
            "<div class=cap>未连接数据库</div>",
        )

    def test_no_database_gives_no_devices_and_does_not_ask(self):
        with mock.patch.object(
            self.src, "list_machines", wraps=self.src.list_machines
        ) as asked:
            self.assertEqual(
                self.section("")[0],
                "<div class=cap>当前数据库中没有设备</div>",
            )
        asked.assert_not_called()

    def test_a_device_without_data_cannot_be_ticked(self):
        m, _ = self.section()
        self.assertIn(
            f"<label class='ck off'><input type=checkbox name=machine value='{NO_DATA}' disabled>",
            m,
        )
        self.assertIn(f"<span data-m='{NO_DATA}'>无数据</span>", m)
        self.assertIn(f"<span data-m='{MACHINE}'></span>", m)

    def test_devices_with_data_are_ticked_the_first_time(self):
        m, _ = self.section()
        self.assertIn(f"value='{MACHINE}' checked>", m)
        self.assertIn(f"value='{SECOND_MACHINE}' checked>", m)

    def test_after_a_report_the_previous_choice_is_remembered(self):
        m, _ = self.section(form={"machine": [SECOND_MACHINE]})
        self.assertIn(f"value='{MACHINE}'>", m)
        self.assertIn(f"value='{SECOND_MACHINE}' checked>", m)

    def test_a_remembered_device_without_data_stays_unticked(self):
        m, _ = self.section(form={"machine": [NO_DATA]})
        self.assertNotIn(f"value='{NO_DATA}' checked", m)

    def test_names_are_escaped(self):
        self.use_export(
            rename(('"分配箱"', '"<i>泵</i>"'), ('"D-00001"', '"M\'1"'))
        )
        on_site(self.src, {"M'1": "<g>"})
        m, _ = self.section()
        self.assertIn("&lt;i&gt;泵&lt;/i&gt;", m)
        self.assertNotIn("<i>", m)
        self.assertNotIn("<g>", m)
        self.assertIn("<b>&lt;g&gt;</b>", m)
        self.assertIn("value='M&#x27;1'", m)

    def test_only_the_administrator_gets_the_picture_buttons(self):
        self.assertNotIn("thumb", self.section(role="operator")[0])
        self.assertIn(
            f"<em class='thumb' data-no='{MACHINE}' title=选测点图>＋</em>",
            self.section()[0],
        )

    def test_a_device_with_a_picture_shows_it_as_a_thumbnail(self):
        (self.tmp / "pics" / f"{MACHINE}.png").write_bytes(png(4, 4))
        m, _ = self.section()
        self.assertIn(
            f"<em class='thumb has' data-no='{MACHINE}' title=换测点图 "
            f"style=\"background-image:url('/picture?m={MACHINE}&db={DATABASE}')\"></em>",
            m,
        )
        self.assertIn("title=选测点图>＋</em>", m)

    def test_a_tif_picture_is_marked_with_a_word_not_drawn(self):
        pics = self.tmp / "pics"
        (pics / f"{MACHINE}.tif").write_bytes(b"II*\x00")
        m, _ = self.section()
        self.assertIn(
            f"<em class='thumb has' data-no='{MACHINE}' title=换测点图>图</em>",
            m,
        )
        for ext in (".jpg", ".jpeg", ".bmp", ".gif"):
            with self.subTest(ext):
                (pics / f"{MACHINE}.tif").unlink(missing_ok=True)
                (pics / f"{MACHINE}{ext}").write_bytes(b"x")
                self.assertIn(
                    f"background-image:url('/picture?m={MACHINE}",
                    self.section()[0],
                )
                (pics / f"{MACHINE}{ext}").unlink()

    def test_values_are_listed_under_the_names_fang_zong_uses(self):
        _, i = self.section()
        self.assertEqual(
            re.findall(r"<div class=cap><b>(.*?)</b>", i),
            ["冲击脉冲", "振动速度", "振动加速度", "高清包络"],
        )
        self.assertIn(
            "<div class=cap><b>振动速度</b> <span>（5 项）</span>"
            " <small style='color:#86868b'>1000 Hz, 1600 线数，振动速度</small></div>"
            "<div class=two>"
            "<label class='ck'><input type=checkbox name=item value='位移 Rms'>位移 Rms</label>"
            "<label class='ck'><input type=checkbox name=item value='速度 RMS' checked>速度 RMS</label>"
            "<label class='ck'><input type=checkbox name=item value='加速度 Rms'>加速度 Rms</label>"
            "<label class='ck'><input type=checkbox name=item value='速度峰值'>速度峰值</label>"
            "<label class='ck'><input type=checkbox name=item value='速度峰峰值'>速度峰峰值</label>"
            "</div>",
            i,
        )
        self.assertIn(
            "<label class='ck'><input type=checkbox name=item value='速度 RMS（加速度）'>"
            "速度 RMS</label>",
            i,
        )

    def test_the_default_values_are_ticked_and_the_others_are_not(self):
        _, i = self.section()
        self.assertIn("value='速度 RMS' checked", i)
        self.assertIn("value='位移 Rms'>", i)
        _, i = self.section(form={"item": ["位移 Rms"]})
        self.assertIn("value='位移 Rms' checked", i)
        self.assertIn("value='速度 RMS'>", i)

    def test_a_value_that_cannot_be_read_is_greyed_with_its_reason(self):
        _, i = self.section()
        self.assertIn(
            "<label class='ck off'><input type=checkbox name=item value='LR' disabled>LR（无记录）</label>",
            i,
        )
        self.assertIn(
            "<label class='ck'><input type=checkbox name=item value='HDm' checked>HDm</label>",
            i,
        )
        self.assertIn("<b>冲击脉冲</b> <span>（6 项）</span>", i)

    def test_the_database_setup_name_is_added_in_grey_unless_it_repeats(self):
        _, i = self.section()
        self.assertIn(
            "<b>振动速度</b> <span>（5 项）</span>"
            " <small style='color:#86868b'>1000 Hz, 1600 线数，振动速度</small>",
            i,
        )

        def named_as_its_family(groups):
            group_of(groups, VELOCITY)["name"] = "振动速度"
            return groups

        catalog_changed(self.src, named_as_its_family)
        self.assertIn(
            "<b>振动速度</b> <span>（5 项）</span></div>", self.section()[1]
        )

    def test_a_group_with_nothing_readable_shows_why(self):
        def nothing_readable(groups):
            group_of(groups, ENVELOPE).update(values=[], reason="无记录")
            return groups

        catalog_changed(self.src, nothing_readable)
        _, i = self.section()
        self.assertTrue(
            i.endswith(
                "<div class=cap><b>高清包络</b> <span>（无记录）</span>"
                " <small style='color:#86868b'>100 阶次, 3200 线数，高清包络值</small></div>"
            ),
            i[-300:],
        )

    def test_no_catalog_at_all(self):
        catalog_changed(self.src, lambda groups: [])
        self.assertEqual(
            self.section()[1], "<div class=cap>当前数据库未配置测量技术</div>"
        )
        self.assertEqual(
            self.section(src=NOT_CONNECTED())[1],
            "<div class=cap>未连接数据库</div>",
        )


if __name__ == "__main__":
    unittest.main()
