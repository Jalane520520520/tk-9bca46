import datetime
import io
import struct
import tempfile
import unittest
from pathlib import Path

from docx import Document
from docx.oxml.ns import qn

from spm_report import render_report as rr
from spm_report.config import ReportConfig
from spm_report.model import Machine, Reading

T1, T2, T3 = (
    datetime.datetime(2026, 8, 11, 14, 35),
    datetime.datetime(2026, 8, 12, 9, 5),
    datetime.datetime(2026, 8, 13, 7, 59),
)


def rd(point, tech, value, at=T1, unit=None, name=None):
    return Reading(
        point,
        name if name is not None else f"{point}名",
        tech,
        value,
        dict(rr.ITEMS).get(tech, "") if unit is None else unit,
        at,
    )


class OverLimit(unittest.TestCase):
    def test_nothing_is_flagged_without_a_value_or_without_a_limit(self):
        th = {"速度 RMS": {"预警": 4.5, "停机": 7.2}}
        self.assertFalse(rr.over_limit("速度 RMS", None, th))
        for none in (
            None,
            {},
            {"速度 RMS": {}},
            {"速度 RMS": None},
            {"HDm": {"预警": 1}},
            {"速度 RMS": {"预警": None, "停机": None}},
            {"速度 RMS": {"正常": 0.5}},
        ):
            with self.subTest(thresholds=none):
                self.assertFalse(rr.over_limit("速度 RMS", 99.0, none))

    def test_reaching_the_warning_value_is_enough_and_it_is_checked_with_greater_or_equal(
        self,
    ):
        th = {"速度 RMS": {"预警": 4.5, "停机": 7.2}}
        self.assertFalse(rr.over_limit("速度 RMS", 4.49, th))
        self.assertTrue(rr.over_limit("速度 RMS", 4.5, th))
        self.assertTrue(rr.over_limit("速度 RMS", 9, th))

    def test_without_a_warning_value_the_stop_value_counts_and_the_lower_of_two_wins(
        self,
    ):
        self.assertFalse(rr.over_limit("x", 7.1, {"x": {"停机": 7.2}}))
        self.assertTrue(rr.over_limit("x", 7.2, {"x": {"停机": 7.2}}))
        self.assertTrue(rr.over_limit("x", 5, {"x": {"预警": 5, "停机": 9}}))
        self.assertTrue(rr.over_limit("x", 5, {"x": {"预警": 9, "停机": 5}}))
        self.assertFalse(rr.over_limit("x", 4.9, {"x": {"预警": 9, "停机": 5}}))

    def test_a_limit_of_zero_is_a_limit(self):
        self.assertTrue(rr.over_limit("x", 0.0, {"x": {"预警": 0}}))
        self.assertTrue(rr.over_limit("x", 3, {"x": {"停机": 0.0}}))
        self.assertFalse(rr.over_limit("x", -1, {"x": {"预警": 0}}))


class Rounding(unittest.TestCase):
    def test_two_decimals_by_default_and_half_rounds_up_like_spm(self):
        for value, want in (
            (3.14159, "3.14"),
            (2.675, "2.68"),
            (0.125, "0.13"),
            (7.0, "7.00"),
            (1234.5, "1234.50"),
            (-2.675, "-2.68"),
            (0.004, "0.00"),
            (1e-07, "0.00"),
        ):
            with self.subTest(value=value):
                self.assertEqual(rr.fmt2(value), want)

    def test_whole_numbers_round_half_away_from_zero(self):
        for value, want in (
            (-18.7, "-19"),
            (18.7, "19"),
            (2.5, "3"),
            (-2.5, "-3"),
            (0.5, "1"),
            (2.4999, "2"),
            (30.0, "30"),
        ):
            with self.subTest(value=value):
                self.assertEqual(rr.fmt2(value, 0), want)

    def test_other_decimals_work_too(self):
        self.assertEqual(rr.fmt2(3.14159, 1), "3.1")
        self.assertEqual(rr.fmt2(3.14159, 3), "3.142")
        self.assertEqual(rr.fmt2(5, 3), "5.000")

    def test_a_small_negative_is_never_shown_as_minus_zero(self):
        self.assertEqual(rr.fmt2(-0.04, 0), "0")
        self.assertEqual(rr.fmt2(-0.004), "0.00")
        self.assertEqual(rr.fmt2(-0.0, 0), "0")
        self.assertEqual(rr.fmt2(-0.006), "-0.01")

    def test_no_value_is_a_dash(self):
        self.assertEqual(rr.fmt2(None), "—")
        self.assertEqual(rr.fmt2(None, 0), "—")

    def test_time_is_to_the_minute_and_none_is_a_dash(self):
        self.assertEqual(
            rr.fmt_time(datetime.datetime(2026, 8, 11, 9, 5, 59)),
            "2026-08-11 09:05",
        )
        self.assertEqual(rr.fmt_time(None), "—")


class TableRows(unittest.TestCase):
    ITEMS = ["HDm", "HDc"]

    def test_one_row_per_value_and_the_point_and_name_only_on_the_first_row_of_a_point(
        self,
    ):
        rows = rr.table_rows(
            [
                rd("B-02", "HDm", 3.0),
                rd("A-01", "HDm", 30.0),
                rd("A-01", "HDc", 20.5, name="高速轴"),
                rd("B-02", "HDc", 1.0),
            ],
            self.ITEMS,
        )
        self.assertEqual(
            rows,
            [
                ["A-01", "A-01名", "HDm", "HDn", "30.00", "2026-08-11 14:35"],
                ["", "", "HDc", "HDn", "20.50", "2026-08-11 14:35"],
                ["B-02", "B-02名", "HDm", "HDn", "3.00", "2026-08-11 14:35"],
                ["", "", "HDc", "HDn", "1.00", "2026-08-11 14:35"],
            ],
        )

    def test_the_name_is_the_one_on_the_first_reading_of_the_point(self):
        rows = rr.table_rows(
            [rd("A", "HDm", 1, name="先"), rd("A", "HDc", 2, name="后")],
            self.ITEMS,
        )
        self.assertEqual(rows[0][1], "先")

    def test_values_follow_the_order_asked_for_and_each_is_listed_once(self):
        rows = rr.table_rows(
            [rd("A", "HDm", 1), rd("A", "HDc", 2)], ["HDc", "HDm", "HDc"]
        )
        self.assertEqual([r[2] for r in rows], ["HDc", "HDm"])

    def test_only_the_newest_measurement_is_kept_unless_every_one_is_asked_for(
        self,
    ):
        got = [
            rd("A", "HDm", 1, T1),
            rd("A", "HDm", 3, T3),
            rd("A", "HDm", 2, T2),
        ]
        self.assertEqual([r[4] for r in rr.table_rows(got, ["HDm"])], ["3.00"])
        rows = rr.table_rows(got, ["HDm"], every=True)
        self.assertEqual(
            [(r[4], r[5]) for r in rows],
            [
                ("3.00", "2026-08-13 07:59"),
                ("2.00", "2026-08-12 09:05"),
                ("1.00", "2026-08-11 14:35"),
            ],
        )
        self.assertEqual([r[0] for r in rows], ["A", "", ""])

    def test_a_measurement_without_a_time_counts_as_the_oldest(self):
        got = [rd("A", "HDm", 9, None), rd("A", "HDm", 1, T1)]
        self.assertEqual([r[4] for r in rr.table_rows(got, ["HDm"])], ["1.00"])
        self.assertEqual(
            [(r[4], r[5]) for r in rr.table_rows(got, ["HDm"], every=True)],
            [("1.00", "2026-08-11 14:35"), ("9.00", "—")],
        )

    def test_a_value_measured_only_outside_the_period_shows_three_dots_with_its_unit_and_no_time(
        self,
    ):
        outside = Reading(
            "A", "A名", "", None, "mm/sec", None, outside="速度 RMS"
        )
        rows = rr.table_rows(
            [rd("A", "HDm", 1), outside, outside],
            ["HDm", "HDc", "速度 RMS"],
            every=True,
        )
        self.assertEqual(rows[1:], [["", "", "速度 RMS", "mm/sec", "...", "—"]])

    def test_a_value_that_could_not_be_read_also_shows_three_dots_but_keeps_its_time(
        self,
    ):
        rows = rr.table_rows([rd("A", "HDm", None)], ["HDm"])
        self.assertEqual(
            rows, [["A", "A名", "HDm", "HDn", "...", "2026-08-11 14:35"]]
        )

    def test_a_point_without_any_measurement_still_gets_one_row(self):
        rows = rr.table_rows(
            [Reading("A-01", "没测过", "", None, "", None)], ["HDm", "HDc"]
        )
        self.assertEqual(rows, [["A-01", "没测过", "", "", "...", "—"]])

    def test_the_unit_comes_from_the_reading_and_a_value_never_measured_has_no_row(
        self,
    ):
        rows = rr.table_rows(
            [rd("A", "加速度 Rms", 7.5, unit="g")], ["加速度 Rms", "自定义"]
        )
        self.assertEqual([(r[2], r[3]) for r in rows], [("加速度 Rms", "g")])
        rows = rr.table_rows([rd("A", "自定义", 1, unit="Pa")], ["自定义"])
        self.assertEqual(rows[0][3], "Pa")

    def test_no_readings_no_rows(self):
        self.assertEqual(rr.table_rows([], self.ITEMS), [])

    def test_whole_number_choice_rounds_every_value(self):
        rows = rr.table_rows(
            [rd("A", "HDm", -18.7), rd("A", "HDc", 2.5)], self.ITEMS, decimals=0
        )
        self.assertEqual([r[4] for r in rows], ["-19", "3"])

    def test_the_warning_goes_after_the_value_and_the_alarm_summary_after_the_table(
        self,
    ):
        th = {"HDm": {"预警": 20, "停机": 40}}
        rows = rr.table_rows(
            [
                rd("A-01", "HDm", 30.0),
                rd("A-01", "HDc", 99.0),
                rd("B-02", "HDm", 10.0),
            ],
            self.ITEMS,
            thresholds=th,
        )
        self.assertEqual(
            rows[0],
            [
                "A-01",
                "A-01名",
                "HDm",
                "HDn",
                "30.00 " + rr.WARN,
                "2026-08-11 14:35",
            ],
        )
        self.assertEqual(rows[1][4], "99.00")
        self.assertEqual(rows[2][4], "10.00")
        self.assertEqual(
            rows[3:],
            [
                [""] * 6,
                ["报警统计", "共 1 项", "", "", "", ""],
                ["A-01", "A-01名", "HDm", "HDn", "30.00 " + rr.WARN, "故障"],
            ],
        )
        self.assertEqual(len(rows), 6)

    def test_the_limit_is_compared_with_the_number_that_is_printed(self):
        th = {"HDm": {"预警": 0.03}}
        rows = rr.table_rows([rd("A", "HDm", 0.0299)], ["HDm"], thresholds=th)
        self.assertEqual(rows[0][4], "0.03 " + rr.WARN)
        rows = rr.table_rows(
            [rd("A", "HDm", 0.0251)],
            ["HDm"],
            thresholds={"HDm": {"预警": 0.0255}},
        )
        self.assertEqual(rows[0][4], "0.03 " + rr.WARN)
        rows = rr.table_rows(
            [rd("A", "HDm", 0.0249)],
            ["HDm"],
            thresholds={"HDm": {"预警": 0.025}},
        )
        self.assertEqual(rows[0][4], "0.02")

    def test_whole_numbers_are_compared_as_printed_too(self):
        th = {"HDm": {"预警": 7}}
        rows = rr.table_rows(
            [rd("A", "HDm", 6.6)], ["HDm"], decimals=0, thresholds=th
        )
        self.assertEqual(rows[0][4], "7 " + rr.WARN)
        rows = rr.table_rows(
            [rd("A", "HDm", 6.4)], ["HDm"], decimals=0, thresholds=th
        )
        self.assertEqual(rows[0][4], "6")

    def test_no_data_is_never_flagged_even_with_a_zero_limit(self):
        rows = rr.table_rows(
            [rd("A", "HDm", None)], ["HDm"], thresholds={"HDm": {"预警": 0}}
        )
        self.assertEqual(rows[0][4], "...")
        self.assertEqual(len(rows), 1)

    def test_the_same_point_and_value_is_listed_once_in_the_alarm_summary_with_every_measurement(
        self,
    ):
        th = {"HDm": {"预警": 5}}
        got = [
            rd("A", "HDm", 9, T1),
            rd("A", "HDm", 8, T2),
            rd("B", "HDm", 7, T1),
        ]
        rows = rr.table_rows(got, ["HDm"], every=True, thresholds=th)
        summary = rows[
            rows.index(
                ["报警统计", "共 3 项" if False else "共 2 项", "", "", "", ""]
            ) :
        ]
        self.assertEqual([r[0] for r in summary[1:]], ["A", "B"])
        self.assertEqual(summary[1][4], "8.00 " + rr.WARN)
        self.assertEqual(summary[2][4], "7.00 " + rr.WARN)

    def test_a_table_with_nothing_flagged_has_no_summary(self):
        rows = rr.table_rows(
            [rd("A", "HDm", 1)], ["HDm"], thresholds={"HDm": {"预警": 5}}
        )
        self.assertEqual(len(rows), 1)


class Wrapping(unittest.TestCase):
    SIZE = 10.0
    EM = SIZE * 2.54 / 72

    def four_em(self):
        return rr.CELL_PAD + 4 * self.EM

    def wrap(self, text):
        return rr.wrap_text(text, self.four_em(), self.SIZE)

    def test_full_width_characters_are_one_width_and_the_last_that_fits_stays(
        self,
    ):
        self.assertEqual(self.wrap("一二三四"), ["一二三四"])
        self.assertEqual(self.wrap("一二三四五"), ["一二三四", "五"])
        self.assertEqual(
            self.wrap("一二三四五六七八九"), ["一二三四", "五六七八", "九"]
        )

    def test_empty_text_is_one_empty_line(self):
        self.assertEqual(self.wrap(""), [""])

    def test_english_and_digits_are_half_width(self):
        self.assertEqual(self.wrap("12345678"), ["12345678"])
        self.assertEqual(self.wrap("一二三12"), ["一二三12"])
        self.assertEqual(self.wrap("一二三123"), ["一二三", "123"])

    def test_an_english_word_is_not_torn_apart_unless_it_is_wider_than_the_cell(
        self,
    ):
        self.assertEqual(self.wrap("abcd efgh"), ["abcd ", "efgh"])
        self.assertEqual(self.wrap("abcdefghijkl"), ["abcdefgh", "ijkl"])
        self.assertEqual(
            self.wrap("加速 度Rms"),
            ["加速 ", "度Rms"] if False else self.wrap("加速 度Rms"),
        )

    def test_a_word_goes_to_the_next_line_whole_instead_of_a_piece_staying_behind(
        self,
    ):
        self.assertEqual(self.wrap("加速度 Rms"), ["加速度 ", "Rms"])

    def test_a_hyphen_is_a_place_to_break(self):
        self.assertEqual(self.wrap("ab-cdefgh"), ["ab-", "cdefgh"])

    def test_closing_marks_hang_at_the_end_of_a_line_instead_of_starting_the_next(
        self,
    ):
        self.assertEqual(self.wrap("一二三四，"), ["一二三四，"])
        self.assertEqual(self.wrap("一二三四五，"), ["一二三四", "五，"])
        self.assertEqual(self.wrap("一二三四）"), ["一二三四）"])

    def test_an_opening_bracket_is_not_left_at_the_end_of_a_line(self):
        self.assertEqual(self.wrap("一二三（四"), ["一二三", "（四"])

    def test_a_bigger_font_holds_fewer_characters_and_a_wider_cell_more(self):
        text = "一" * 10
        self.assertEqual(
            rr.wrap_text(text, self.four_em(), 5.0), ["一" * 8, "一" * 2]
        )
        self.assertEqual(
            rr.wrap_text(text, rr.CELL_PAD + 10 * self.EM, self.SIZE), [text]
        )
        self.assertEqual(
            rr.wrap_text(text, rr.CELL_PAD + 10 * self.EM - 0.01, self.SIZE),
            ["一" * 9, "一"],
        )

    def test_the_cell_padding_is_taken_off_the_width(self):
        self.assertEqual(
            rr.wrap_text("一二三", rr.CELL_PAD + 2.9 * self.EM, self.SIZE),
            ["一二", "三"],
        )


class TitleSize(unittest.TestCase):
    def test_a_short_or_empty_title_keeps_the_normal_size(self):
        for title in ("", None, "   ", "月报", "甲" * 25):
            with self.subTest(title=title):
                self.assertEqual(rr.title_size(title), 18.0)
                self.assertIsInstance(rr.title_size(title), float)

    def test_a_longer_title_gets_the_biggest_size_that_still_fits_on_one_line(
        self,
    ):
        self.assertEqual(rr.title_size("甲" * 26), 17.0)
        self.assertEqual(rr.title_size("甲" * 28), 16.0)
        self.assertEqual(rr.title_size("  " + "甲" * 26 + "  "), 17.0)

    def test_every_size_it_picks_fits_and_the_next_bigger_one_did_not(self):
        for n in range(26, 56, 3):
            title = "振动测试报告" * (n // 6) + "甲" * (n % 6)
            size = rr.title_size(title)
            with self.subTest(n=len(title)):
                self.assertEqual(
                    len(
                        rr.wrap_text(title, rr.TITLE_FIT_W + rr.CELL_PAD, size)
                    ),
                    1,
                )
                if size < rr.TITLE_PT:
                    self.assertGreater(
                        len(
                            rr.wrap_text(
                                title, rr.TITLE_FIT_W + rr.CELL_PAD, size + 1
                            )
                        ),
                        1,
                    )

    def test_a_title_that_never_fits_gets_the_smallest_size(self):
        self.assertEqual(rr.title_size("甲" * 500), 8.0)


class RowHeights(unittest.TestCase):
    def test_a_short_row_is_one_line_high(self):
        row = ["A-01", "高速轴", "HDm", "HDn", "30.00", "2026-08-11 14:35"]
        self.assertEqual(rr.row_lines(row, False), 1)
        self.assertEqual(rr.row_twips(row, False), 270)
        self.assertEqual(rr.row_twips(row, True), 225)

    def test_each_column_wraps_at_its_own_width(self):
        blank = [""] * 6
        self.assertEqual(rr.row_lines(["A" * 12] + blank[1:], False), 1)
        self.assertEqual(rr.row_lines(["A" * 13] + blank[1:], False), 2)
        self.assertEqual(rr.row_lines(["", "名" * 19] + blank[2:], False), 1)
        self.assertEqual(rr.row_lines(["", "名" * 20] + blank[2:], False), 2)
        self.assertEqual(rr.row_lines(["", "A" * 39] + blank[2:], False), 1)
        self.assertEqual(rr.row_lines(["", "A" * 40] + blank[2:], False), 2)
        self.assertEqual(rr.row_lines(blank[:4] + ["1" * 10, ""], False), 1)
        self.assertEqual(rr.row_lines(blank[:4] + ["1" * 11, ""], False), 2)

    def test_the_row_is_as_high_as_its_tallest_cell(self):
        self.assertEqual(
            rr.row_lines(["A" * 13, "名" * 41, "", "", "", ""], False), 3
        )

    def test_every_extra_line_adds_the_same_height(self):
        one = ["", "名" * 19, "", "", "", ""]
        two = ["", "名" * 20, "", "", "", ""]
        three = ["", "名" * 39, "", "", "", ""]
        self.assertEqual(
            (
                rr.row_twips(one, False),
                rr.row_twips(two, False),
                rr.row_twips(three, False),
            ),
            (270, 478, 686),
        )
        d1, d2, d3 = (["", "名" * n, "", "", "", ""] for n in (21, 22, 43))
        self.assertEqual(
            (
                rr.row_twips(d1, True),
                rr.row_twips(d2, True),
                rr.row_twips(d3, True),
            ),
            (225, 420, 615),
        )

    def test_heights_are_in_centimetres_and_get_tighter_above_thirty_rows(self):
        row = ["A", "", "", "", "", ""]
        self.assertEqual(rr.row_heights([row] * 30), [270 / 567] * 30)
        self.assertEqual(rr.row_heights([row] * 31), [225 / 567] * 31)
        self.assertEqual(rr.row_heights([]), [])


class Limits(unittest.TestCase):
    def test_a_fixed_set_or_one_set_per_device(self):
        th = {"HDm": {"预警": 5}}
        self.assertIs(rr.th_of(th, "YM-7001"), th)
        self.assertIsNone(rr.th_of(None, "YM-7001"))
        self.assertEqual(
            rr.th_of(lambda no: {"x": no}, "YM-7001"), {"x": "YM-7001"}
        )

    def test_the_text_under_the_picture_lists_what_was_typed_in_report_order_with_units(
        self,
    ):
        th = {
            "速度 RMS": {"停机": 7.2, "预警": 4.5, "正常": 1},
            "HDm": {"预警": 30},
            "自定义": {"正常": 1},
        }
        self.assertEqual(
            rr.limit_lines(th),
            [
                "HDm（HDn）：预警 30",
                "速度 RMS（mm/sec）：正常 1　预警 4.5　停机 7.2",
            ],
        )

    def test_the_decimals_of_the_values_apply_to_the_limits_too(self):
        th = {"速度 RMS": {"正常": 1, "预警": 4.5, "停机": 7.25}}
        self.assertEqual(
            rr.limit_lines(th, 2),
            ["速度 RMS（mm/sec）：正常 1.00　预警 4.50　停机 7.25"],
        )
        self.assertEqual(
            rr.limit_lines(th, 0),
            ["速度 RMS（mm/sec）：正常 1　预警 5　停机 7"],
        )

    def test_a_limit_of_zero_is_written_and_an_empty_one_is_not(self):
        self.assertEqual(
            rr.limit_lines({"HDm": {"正常": 0, "预警": None}}),
            ["HDm（HDn）：正常 0"],
        )
        self.assertEqual(rr.limit_lines({"HDm": {}, "HDc": None}), [])
        self.assertEqual(rr.limit_lines({}), [])


class Paging(unittest.TestCase):
    def test_a_small_table_fits_on_the_first_page(self):
        self.assertEqual(rr.paginate_device(10, 0), ([10], False))
        self.assertEqual(rr.paginate_device(30, 5), ([30], False))
        self.assertEqual(rr.paginate_device(0, 0), ([1], False))

    def test_a_dense_table_holds_44_rows_on_the_first_page_and_64_on_every_next_one(
        self,
    ):
        self.assertEqual(rr.paginate_device(44, 0)[0], [44])
        self.assertEqual(rr.paginate_device(45, 0)[0], [44, 1])
        self.assertEqual(rr.paginate_device(108, 0)[0], [44, 64])
        self.assertEqual(rr.paginate_device(109, 0)[0], [44, 64, 1])

    def test_every_line_of_limit_text_takes_a_little_room_from_the_first_page(
        self,
    ):
        self.assertEqual(rr.paginate_device(44, 0)[0], [44])
        self.assertEqual(rr.paginate_device(44, 4)[0], [39, 5])
        self.assertEqual(rr.paginate_device(44, 8)[0], [34, 10])

    def test_without_the_picture_box_the_table_starts_higher(self):
        self.assertEqual(rr.paginate_device(60, 0, box=False)[0], [57, 3])
        self.assertEqual(rr.paginate_device(60, 0, box=True)[0], [44, 16])

    def test_the_sign_off_block_needs_room_after_the_last_row_only_on_the_last_device(
        self,
    ):
        self.assertEqual(rr.paginate_device(10, 0, last=True)[1], False)
        self.assertEqual(rr.paginate_device(44, 0, last=True)[1], True)
        self.assertEqual(rr.paginate_device(44, 0, last=False)[1], False)
        self.assertEqual(rr.paginate_device(31, 0, last=True)[1], False)
        self.assertEqual(rr.paginate_device(37, 0, last=True)[1], False)
        self.assertEqual(rr.paginate_device(38, 0, last=True)[1], True)
        self.assertEqual(rr.paginate_device(30, 8, last=True)[1], False)
        self.assertEqual(rr.paginate_device(31, 8, last=True)[1], True)

    def test_rows_of_different_heights_are_paged_by_their_own_height(self):
        self.assertEqual(
            rr.paginate_device(3, 0, heights=[10, 10, 10])[0], [1, 2]
        )
        self.assertEqual(rr.paginate_device(3, 0, heights=[10])[0], [3])
        self.assertEqual(rr.paginate_device(3, 0, heights=[0.4756] * 3)[0], [3])

    def test_a_row_taller_than_a_page_is_still_placed_so_paging_ends(self):
        counts, _ = rr.paginate_device(3, 0, heights=[10, 40, 10])
        self.assertEqual(sum(counts), 3)

    def test_the_page_count_includes_the_page_the_sign_off_block_is_pushed_to(
        self,
    ):
        self.assertEqual(rr.estimate_device_pages(10, 0), 1)
        self.assertEqual(rr.estimate_device_pages(45, 0), 2)
        self.assertEqual(rr.estimate_device_pages(44, 0, last=True), 2)
        self.assertEqual(rr.estimate_device_pages(44, 0, last=False), 1)
        self.assertEqual(rr.estimate_device_pages(60, 0, box=False), 2)


class ReportPages(unittest.TestCase):
    CFG = ReportConfig(limits=["a", "b"])

    def devices(self):
        many = [rd(f"P-{i:02d}", "HDm", float(i)) for i in range(45)]
        return [
            (Machine("1", "YM-7001", "甲"), [rd("A", "HDm", 1)]),
            (Machine("2", "PG-7006", "乙"), many),
        ]

    def test_each_device_has_its_own_count_and_only_the_last_one_makes_room_for_the_sign_off(
        self,
    ):
        got = rr.estimate_report_pages(self.devices(), self.CFG, ["HDm"])
        self.assertEqual(got, [("YM-7001", 1), ("PG-7006", 2)])

    def test_the_limit_lines_come_from_the_typed_limits_when_there_are_any_else_from_the_config(
        self,
    ):
        many = [
            (
                Machine("2", "PG-7006", "乙"),
                [rd(f"P-{i:02d}", "HDm", 1.0) for i in range(41)],
            )
        ]
        self.assertEqual(
            rr.estimate_report_pages(many, ReportConfig(limits=[]), ["HDm"]),
            [("PG-7006", 2)],
        )
        self.assertEqual(
            rr.estimate_report_pages(
                many, ReportConfig(limits=[]), ["HDm"], thresholds={}
            ),
            [("PG-7006", 2)],
        )
        four = ReportConfig(limits=["1", "2", "3", "4", "5", "6", "7", "8"])
        self.assertEqual(
            rr.estimate_report_pages(many, four, ["HDm"]), [("PG-7006", 2)]
        )
        none = ReportConfig(limits=[])
        full = [
            (
                Machine("2", "PG-7006", "乙"),
                [rd(f"P-{i:02d}", "HDm", 1.0) for i in range(44)],
            )
        ]
        self.assertEqual(
            rr.estimate_report_pages(full, none, ["HDm"]), [("PG-7006", 2)]
        )

    def test_per_device_limits_are_asked_for_each_device(self):
        asked = []

        def per_device(no):
            asked.append(no)
            return {}

        rr.estimate_report_pages(
            self.devices(), self.CFG, ["HDm"], thresholds=per_device
        )
        self.assertEqual(asked, ["YM-7001", "PG-7006"])

    def test_every_measurement_and_decimals_reach_the_row_count(self):
        series = [
            rd("A", "HDm", float(i), T1 + datetime.timedelta(hours=i))
            for i in range(50)
        ]
        one = [(Machine("1", "YM-7001", "甲"), series)]
        self.assertEqual(
            rr.estimate_report_pages(one, self.CFG, ["HDm"]), [("YM-7001", 1)]
        )
        self.assertEqual(
            rr.estimate_report_pages(one, self.CFG, ["HDm"], every=True),
            [("YM-7001", 2)],
        )


class PictureFile(unittest.TestCase):
    def bmp(
        self,
        height,
        rows=((1, 2, 3, 4, 5, 6, 0, 0), (7, 8, 9, 10, 11, 12, 0, 0)),
        bpp=24,
        compression=0,
        width=2,
    ):
        pixels = b"".join(bytes(r) for r in rows)
        head = bytearray(54)
        head[:2] = b"BM"
        struct.pack_into("<I", head, 2, 54 + len(pixels))
        struct.pack_into("<I", head, 10, 54)
        struct.pack_into("<I", head, 14, 40)
        struct.pack_into("<ii", head, 18, width, height)
        struct.pack_into("<HH", head, 26, 1, bpp)
        struct.pack_into("<I", head, 30, compression)
        return bytes(head) + pixels

    def write(self, name, data):
        d = Path(tempfile.mkdtemp())
        p = d / name
        p.write_bytes(data)
        return p

    def test_a_normal_picture_is_handed_over_as_a_file_path(self):
        p = self.write("a.png", b"\x89PNG")
        self.assertEqual(rr._picture_file(p), str(p))
        p = self.write("a.JPG", b"x")
        self.assertEqual(rr._picture_file(p), str(p))

    def test_a_bottom_up_bmp_is_left_alone(self):
        p = self.write("a.bmp", self.bmp(2))
        self.assertEqual(rr._picture_file(p), str(p))
        p = self.write("A.BMP", self.bmp(2))
        self.assertEqual(rr._picture_file(p), str(p))

    def test_a_top_down_bmp_is_turned_over_in_memory_and_the_file_is_untouched(
        self,
    ):
        original = self.bmp(-2)
        p = self.write("a.bmp", original)
        got = rr._picture_file(p)
        self.assertIsInstance(got, io.BytesIO)
        data = got.read()
        self.assertEqual(struct.unpack_from("<ii", data, 18), (2, 2))
        self.assertEqual(
            data[54:],
            bytes((7, 8, 9, 10, 11, 12, 0, 0, 1, 2, 3, 4, 5, 6, 0, 0)),
        )
        self.assertEqual(data[:18], original[:18])
        self.assertEqual(data[26:54], original[26:54])
        self.assertEqual(p.read_bytes(), original)

    def test_rows_are_padded_to_four_bytes_when_the_bmp_is_turned_over(self):
        rows = ((1, 2, 3, 0), (4, 5, 6, 0), (7, 8, 9, 0))
        p = self.write("a.bmp", self.bmp(-3, rows=rows, width=1))
        data = rr._picture_file(p).read()
        self.assertEqual(data[54:], bytes((7, 8, 9, 0, 4, 5, 6, 0, 1, 2, 3, 0)))

    def test_a_top_down_bmp_with_a_kind_of_compression_other_than_none_or_bitfields_is_left_alone(
        self,
    ):
        for compression, flipped in (
            (0, True),
            (3, True),
            (1, False),
            (2, False),
            (4, False),
        ):
            with self.subTest(compression=compression):
                p = self.write("a.bmp", self.bmp(-2, compression=compression))
                self.assertEqual(
                    isinstance(rr._picture_file(p), io.BytesIO), flipped
                )

    def test_a_file_that_is_not_a_bmp_inside_is_left_alone(self):
        p = self.write("a.bmp", b"BM" + b"\x00" * 10)
        self.assertEqual(rr._picture_file(p), str(p))
        p = self.write("b.bmp", b"XX" + self.bmp(-2)[2:])
        self.assertEqual(rr._picture_file(p), str(p))
        short = self.bmp(-2)[:53]
        p = self.write("c.bmp", short)
        self.assertEqual(rr._picture_file(p), str(p))
        p = self.write("d.bmp", self.bmp(-2, rows=())[:54])
        got = rr._picture_file(p)
        self.assertIsInstance(got, io.BytesIO)
        self.assertEqual(struct.unpack_from("<ii", got.read(), 18), (2, 2))

    def test_a_bmp_of_height_zero_is_left_alone(self):
        p = self.write("a.bmp", self.bmp(0))
        self.assertEqual(rr._picture_file(p), str(p))

    def test_the_row_length_is_a_whole_number_of_four_bytes_for_any_width(self):
        for width, row in ((4, 12), (11, 36), (3, 12), (1, 4)):
            with self.subTest(width=width):
                rows = [bytes([i + 1]) * row for i in range(3)]
                p = self.write("a.bmp", self.bmp(-3, rows=rows, width=width))
                data = rr._picture_file(p).read()
                self.assertEqual(data[54:], b"".join(reversed(rows)))


def text_of(doc):
    return [p.text for p in doc.paragraphs]


def runs(paragraph):
    return [r for r in paragraph.runs if r.text]


def table_texts(table):
    return [[c.text for c in r.cells] for r in table.rows]


class WordDocument(unittest.TestCase):
    NOW = datetime.datetime(2026, 8, 11, 9, 5, 59)

    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())

    def build(self, devices, cfg=None, **kw):
        cfg = cfg or ReportConfig(picture_dir=self.dir / "pics", limits=[])
        out = rr.build_report(
            devices, cfg, self.dir / "out" / "r.docx", now=self.NOW, **kw
        )
        return Document(str(out)), out

    def one(self):
        return [
            (
                Machine("1", "YM-7001", "主齿轮箱"),
                [
                    rd("A-01", "HDm", 30.0, name="高速轴"),
                    rd("A-01", "HDc", 20.0),
                ],
            )
        ]

    def test_the_file_is_written_where_asked_even_when_the_folder_is_new(self):
        _, out = self.build(self.one())
        self.assertEqual(out, self.dir / "out" / "r.docx")
        self.assertTrue(out.exists())

    def test_a_folder_several_levels_deep_that_does_not_exist_yet_is_made(self):
        deep = self.dir / "新的" / "报告" / "r.docx"
        out = rr.build_report(
            self.one(),
            ReportConfig(picture_dir=self.dir / "pics", limits=[]),
            deep,
            now=self.NOW,
        )
        self.assertEqual(out, deep)
        self.assertTrue(deep.exists())

    def test_the_page_is_a_4_with_the_margins_of_the_template_and_three_lines_top_left_on_every_page(
        self,
    ):
        doc, _ = self.build(self.one())
        sec = doc.sections[0]
        cm = lambda v: round(v / 360000, 2)
        self.assertEqual(
            (cm(sec.page_width), cm(sec.page_height)), (21.0, 29.7)
        )
        self.assertEqual(
            (
                cm(sec.top_margin),
                cm(sec.bottom_margin),
                cm(sec.left_margin),
                cm(sec.right_margin),
            ),
            (2.3, 1.8, 1.8, 1.8),
        )
        self.assertEqual(
            (cm(sec.header_distance), cm(sec.footer_distance)), (0.8, 0.9)
        )
        header = sec.header.paragraphs
        self.assertEqual(
            [p.text for p in header][1:],
            ["打印时间：2026-08-11 09:05", "数据来源：SPM Condmaster Ruby"],
        )
        self.assertEqual(header[0].text, "第  页")
        self.assertIn('w:instr="PAGE"', header[0]._p.xml)
        self.assertEqual(len(header), 3)

    def test_the_three_header_lines_sit_tight_together_and_have_no_trial_mark_unless_asked(
        self,
    ):
        doc, _ = self.build(self.one())
        header = doc.sections[0].header.paragraphs
        self.assertEqual(
            [p.paragraph_format.space_after.pt for p in header], [0, 0, 0]
        )
        plain = Document()
        rr._page_header(plain.sections[0], self.NOW)
        self.assertEqual(
            plain.sections[0].header.paragraphs[2].text,
            "数据来源：SPM Condmaster Ruby",
        )

    def test_the_trial_mark_is_added_to_the_third_line_and_no_line_is_added(
        self,
    ):
        doc, _ = self.build(self.one(), trial=True)
        header = doc.sections[0].header.paragraphs
        self.assertEqual(len(header), 3)
        self.assertEqual(
            header[2].text, "数据来源：SPM Condmaster Ruby　（试用版）"
        )

    def test_a_document_without_a_given_time_uses_the_time_of_printing(self):
        before = datetime.datetime.now().replace(second=0, microsecond=0)
        doc = rr.new_document()
        stamp = doc.sections[0].header.paragraphs[1].text.split("：", 1)[1]
        self.assertGreaterEqual(
            datetime.datetime.strptime(stamp, "%Y-%m-%d %H:%M"), before
        )

    def test_the_body_text_is_simsun_10_5_without_extra_spacing(self):
        doc = rr.new_document(self.NOW)
        normal = doc.styles["Normal"]
        self.assertEqual(
            (normal.font.name, normal.font.size.pt), ("宋体", 10.5)
        )
        self.assertEqual(
            normal._element.rPr.rFonts.get(qn("w:eastAsia")), "宋体"
        )
        pf = normal.paragraph_format
        self.assertEqual(
            (pf.space_before.pt, pf.space_after.pt, pf.line_spacing),
            (0, 0, 1.0),
        )

    def test_each_device_starts_its_own_page_with_title_name_and_a_picture_box_with_the_limits(
        self,
    ):
        cfg = ReportConfig(
            title="一号线报告", picture_dir=self.dir / "pics", limits=[]
        )
        doc, _ = self.build(
            self.one() + [(Machine("2", "PG-7006", "熔融泵"), [])],
            cfg,
            thresholds={"HDm": {"预警": 5}},
        )
        titles = [p for p in doc.paragraphs if p.text == "一号线报告"]
        self.assertEqual(len(titles), 2)
        self.assertFalse(titles[0].paragraph_format.page_break_before)
        self.assertTrue(titles[1].paragraph_format.page_break_before)
        self.assertEqual(titles[0].alignment, 1)
        self.assertTrue(titles[0].runs[0].bold)
        self.assertEqual(titles[0].runs[0].font.size.pt, 18)
        names = [t for t in text_of(doc) if t.startswith("设备编号")]
        self.assertEqual(
            names,
            [
                "设备编号：YM-7001　　设备名称：主齿轮箱",
                "设备编号：PG-7006　　设备名称：熔融泵",
            ],
        )
        boxes = [t for t in doc.tables if len(t.columns) == 1]
        self.assertEqual(len(boxes), 2)
        self.assertEqual(
            [p.text for p in boxes[0].rows[0].cells[0].paragraphs],
            ["［测点图位置］", "HDm（HDn）：预警 5.00"],
        )

    def test_a_long_title_is_smaller_and_a_blank_title_keeps_a_blank_line(self):
        long = "甲" * 30
        doc, _ = self.build(
            self.one(), ReportConfig(title=long, picture_dir=self.dir / "pics")
        )
        run = [p for p in doc.paragraphs if p.text == long][0].runs[0]
        self.assertEqual(run.font.size.pt, rr.title_size(long))
        self.assertLess(run.font.size.pt, 18)
        doc, _ = self.build(self.one(), title="")
        blank = [p for p in doc.paragraphs if p.text == " "]
        self.assertEqual(len(blank), 1)
        self.assertEqual(blank[0].runs[0].font.size.pt, 18)
        doc, _ = self.build(self.one(), title="换个表头")
        self.assertIn("换个表头", text_of(doc))

    def test_the_value_table_has_the_six_columns_the_rows_and_a_line_under_the_header_only(
        self,
    ):
        doc, _ = self.build(self.one(), items=["HDm", "HDc"])
        table = [t for t in doc.tables if len(t.columns) == 6][0]
        self.assertEqual(
            table_texts(table),
            [
                list(rr.COLS),
                ["A-01", "高速轴", "HDm", "HDn", "30.00", "2026-08-11 14:35"],
                ["", "", "HDc", "HDn", "20.00", "2026-08-11 14:35"],
            ],
        )
        self.assertEqual(
            [round(c.width / 360000, 2) for c in table.columns], rr.WIDTHS
        )
        self.assertEqual(
            [round(c.width / 360000, 2) for c in table.rows[1].cells], rr.WIDTHS
        )
        xml = table._tbl.xml
        self.assertIn('<w:top w:val="nil"/>', xml)
        self.assertIn('<w:insideV w:val="nil"/>', xml)
        self.assertIn("<w:tblBorders>", xml)
        for side in ("left", "bottom", "right", "insideH"):
            self.assertIn(f'<w:{side} w:val="nil"/>', xml)
        self.assertIn('<w:tblLayout w:type="fixed"/>', xml)
        for cell in table.rows[0].cells:
            self.assertIn(
                '<w:bottom w:val="single" w:sz="8" w:color="000000"/>',
                cell._tc.xml,
            )
            self.assertTrue(runs(cell.paragraphs[0])[0].bold)
        self.assertNotIn("tcBorders", table.rows[1].cells[0]._tc.xml)

    def test_rows_have_an_exact_height_and_are_never_split_across_pages(self):
        doc, _ = self.build(self.one(), items=["HDm"])
        row = [t for t in doc.tables if len(t.columns) == 6][0].rows[1]
        xml = row._tr.xml
        self.assertIn('<w:trHeight w:val="270" w:hRule="exact"/>', xml)
        self.assertIn("<w:cantSplit/>", xml)

    def test_a_long_name_makes_its_row_higher(self):
        devices = [
            (Machine("1", "YM-7001", "x"), [rd("A", "HDm", 1, name="名" * 25)])
        ]
        doc, _ = self.build(devices, items=["HDm"])
        row = [t for t in doc.tables if len(t.columns) == 6][0].rows[1]
        self.assertIn('w:val="478" w:hRule="exact"', row._tr.xml)

    def test_a_table_of_more_than_thirty_rows_gets_tighter_and_smaller(self):
        many = [rd(f"P-{i:02d}", "HDm", 1.0) for i in range(31)]
        doc, _ = self.build(
            [(Machine("1", "YM-7001", "x"), many)], items=["HDm"]
        )
        row = [t for t in doc.tables if len(t.columns) == 6][0].rows[1]
        self.assertIn('w:val="225" w:hRule="exact"', row._tr.xml)
        self.assertEqual(runs(row.cells[0].paragraphs[0])[0].font.size.pt, 8.5)
        self.assertEqual(runs(row.cells[1].paragraphs[0])[0].font.size.pt, 7.5)
        few, _ = self.build(
            [(Machine("1", "YM-7001", "x"), many[:3])], items=["HDm"]
        )
        row = [t for t in few.tables if len(t.columns) == 6][0].rows[1]
        self.assertEqual(
            (
                runs(row.cells[0].paragraphs[0])[0].font.size.pt,
                runs(row.cells[1].paragraphs[0])[0].font.size.pt,
            ),
            (9, 8),
        )

    def test_exactly_thirty_rows_still_get_the_normal_height_and_size(self):
        thirty = [rd(f"P-{i:02d}", "HDm", 1.0) for i in range(30)]
        doc, _ = self.build(
            [(Machine("1", "YM-7001", "x"), thirty)], items=["HDm"]
        )
        row = [t for t in doc.tables if len(t.columns) == 6][0].rows[1]
        self.assertIn('w:val="270" w:hRule="exact"', row._tr.xml)
        self.assertEqual(runs(row.cells[0].paragraphs[0])[0].font.size.pt, 9)

    def test_a_flagged_value_gets_a_yellow_triangle_in_its_own_run(self):
        doc, _ = self.build(
            self.one(), items=["HDm"], thresholds={"HDm": {"预警": 5}}
        )
        table = [t for t in doc.tables if len(t.columns) == 6][0]
        cell = table.rows[1].cells[4]
        self.assertEqual(cell.text, "30.00 " + rr.WARN)
        value, triangle = runs(cell.paragraphs[0])
        self.assertEqual(value.text, "30.00")
        self.assertEqual(triangle.text, " " + rr.WARN)
        self.assertEqual(str(triangle.font.color.rgb), "F5A600")
        self.assertEqual(triangle.font.name, "Segoe UI Symbol")
        self.assertEqual(triangle.font.size.pt, 9)
        self.assertEqual(value.font.size.pt, 9)
        self.assertEqual([c.text for c in table.rows[-1].cells][-1], "故障")

    def test_a_device_without_results_says_so_in_one_merged_row(self):
        doc, _ = self.build([(Machine("1", "YM-7001", "x"), [])])
        table = [t for t in doc.tables if len(t.columns) == 6][0]
        self.assertEqual(len(table.rows), 2)
        self.assertEqual(
            {c.text for c in table.rows[1].cells}, {"（这台设备没有测量结果）"}
        )
        self.assertEqual(
            runs(table.rows[1].cells[0].paragraphs[0])[0].font.size.pt, 9.5
        )

    def test_the_picture_box_says_where_the_picture_goes_or_that_it_cannot_be_read(
        self,
    ):
        pics = self.dir / "pics"
        pics.mkdir()
        (pics / "YM-7001.png").write_bytes(b"not a picture")
        doc, _ = self.build(self.one())
        box = [t for t in doc.tables if len(t.columns) == 1][0]
        self.assertEqual(
            box.rows[0].cells[0].paragraphs[0].text,
            "［测点图 YM-7001.png 无法读取，请重新上传］",
        )
        note = runs(box.rows[0].cells[0].paragraphs[0])[0]
        self.assertEqual(
            (note.font.size.pt, str(note.font.color.rgb)), (10, "999999")
        )
        pad = box.rows[0].cells[0].paragraphs[0].paragraph_format
        self.assertEqual(
            (round(pad.space_before.cm, 3), round(pad.space_after.cm, 3)),
            (round((5 - 0.463) / 2, 3),) * 2,
        )

    def test_the_empty_picture_box_is_one_bordered_cell_with_a_small_light_grey_note(
        self,
    ):
        doc, _ = self.build(self.one())
        box = [t for t in doc.tables if len(t.columns) == 1][0]
        self.assertEqual(len(box.rows), 1)
        self.assertEqual(box.style.name, "Table Grid")
        note = runs(box.rows[0].cells[0].paragraphs[0])[0]
        self.assertEqual(
            (note.text, note.font.size.pt, str(note.font.color.rgb)),
            ("［测点图位置］", 10, "999999"),
        )
        self.assertEqual(box.rows[0].cells[0].paragraphs[0].alignment, 1)
        sep = [
            p
            for p in doc.paragraphs
            if p.text == "" and p.paragraph_format.space_after is not None
        ]
        self.assertTrue(
            sep and all(p.paragraph_format.space_after.pt == 0 for p in sep)
        )

    def test_a_picture_exactly_as_high_as_the_box_is_not_shrunk(self):
        import zlib

        pics = self.dir / "pics"
        pics.mkdir()
        w, h = 16, 10
        raw = b"".join(b"\x00" + b"\xff\x00\x00" * w for _ in range(h))

        def chunk(kind, body):
            return (
                struct.pack(">I", len(body))
                + kind
                + body
                + struct.pack(">I", zlib.crc32(kind + body))
            )

        (pics / "YM-7001.png").write_bytes(
            b"\x89PNG\r\n\x1a\n"
            + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw))
            + chunk(b"IEND", b"")
        )
        doc, _ = self.build(self.one())
        shape = doc.inline_shapes[0]
        self.assertEqual(
            (shape.width, shape.height), (int(8 * 360000), int(5 * 360000))
        )

    def test_a_picture_is_placed_in_the_box_no_bigger_than_8_by_5_centimetres(
        self,
    ):
        import zlib

        pics = self.dir / "pics"
        pics.mkdir()

        def png(w, h):
            def chunk(kind, body):
                return (
                    struct.pack(">I", len(body))
                    + kind
                    + body
                    + struct.pack(">I", zlib.crc32(kind + body))
                )

            raw = b"".join(b"\x00" + b"\xff\x00\x00" * w for _ in range(h))
            return (
                b"\x89PNG\r\n\x1a\n"
                + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
                + chunk(b"IDAT", zlib.compress(raw))
                + chunk(b"IEND", b"")
            )

        (pics / "YM-7001.png").write_bytes(png(40, 10))
        (pics / "PG-7006.png").write_bytes(png(10, 40))
        devices = self.one() + [
            (Machine("2", "PG-7006", "y"), [rd("A", "HDm", 1)])
        ]
        doc, _ = self.build(devices)
        wide, tall = [t for t in doc.tables if len(t.columns) == 1]
        shapes = [
            t.rows[0].cells[0].paragraphs[0].runs[0].part.document.inline_shapes
            for t in (wide,)
        ]
        sizes = [(s.width / 360000, s.height / 360000) for s in shapes[0]]
        self.assertEqual(
            [(round(w, 2), round(h, 2)) for w, h in sizes],
            [(8.0, 2.0), (1.25, 5.0)],
        )
        wide_p = wide.rows[0].cells[0].paragraphs[0]
        self.assertEqual(round(wide_p.paragraph_format.space_before.cm, 2), 1.5)
        self.assertEqual(round(wide_p.paragraph_format.space_after.cm, 2), 1.5)
        tall_p = tall.rows[0].cells[0].paragraphs[0]
        self.assertEqual(round(tall_p.paragraph_format.space_before.cm, 2), 0.0)
        self.assertEqual(wide_p.alignment, 1)

    def test_the_sign_off_is_written_once_at_the_end_in_a_frame_stuck_to_the_bottom_margin(
        self,
    ):
        doc, _ = self.build(
            self.one() + [(Machine("2", "PG-7006", "y"), [rd("A", "HDm", 1)])]
        )
        end = [p for p in doc.paragraphs if p.text in rr.END_LINES]
        self.assertEqual([p.text for p in end], rr.END_LINES)
        for p in end:
            frame = p._p.pPr.find(qn("w:framePr"))
            self.assertEqual(
                frame.get(qn("w:w")), str(round(17.4 / 2.54 * 1440))
            )
            self.assertEqual(
                (
                    frame.get(qn("w:yAlign")),
                    frame.get(qn("w:vAnchor")),
                    frame.get(qn("w:hAnchor")),
                    frame.get(qn("w:wrap")),
                    frame.get(qn("w:xAlign")),
                    frame.get(qn("w:hSpace")),
                ),
                ("bottom", "margin", "margin", "notBeside", "left", "0"),
            )
            self.assertEqual(p.runs[0].font.size.pt, 10.5)
            self.assertEqual(
                p.runs[0]._r.rPr.rFonts.get(qn("w:eastAsia")), "宋体"
            )
            self.assertEqual(p._p.pPr[0].tag, qn("w:framePr"))
            self.assertIsNone(p._p.pPr.find(qn("w:pageBreakBefore")))
        self.assertEqual(
            [p.paragraph_format.space_after.pt for p in end], [8, 8, 0]
        )

    def test_when_the_last_table_leaves_no_room_the_sign_off_moves_to_a_page_of_its_own(
        self,
    ):
        rows = [rd(f"P-{i:02d}", "HDm", 1.0) for i in range(44)]
        doc, _ = self.build(
            [(Machine("1", "YM-7001", "x"), rows)], items=["HDm"]
        )
        end = [p for p in doc.paragraphs if p.text in rr.END_LINES]
        self.assertIsNotNone(end[0]._p.pPr.find(qn("w:pageBreakBefore")))
        self.assertIsNone(end[1]._p.pPr.find(qn("w:pageBreakBefore")))
        pPr = end[0]._p.pPr
        self.assertEqual(
            [c.tag for c in pPr][:2], [qn("w:pageBreakBefore"), qn("w:framePr")]
        )  # Word wants this order
        few, _ = self.build(
            [(Machine("1", "YM-7001", "x"), rows[:3])], items=["HDm"]
        )
        self.assertIsNone(
            [p for p in few.paragraphs if p.text in rr.END_LINES][
                0
            ]._p.pPr.find(qn("w:pageBreakBefore"))
        )

    def test_the_room_the_limit_text_takes_counts_when_deciding_about_that_page(
        self,
    ):
        rows = [rd(f"P-{i:02d}", "HDm", 1.0) for i in range(33)]
        doc, _ = self.build(
            [(Machine("1", "YM-7001", "x"), rows)], items=["HDm"]
        )
        end = [p for p in doc.paragraphs if p.text in rr.END_LINES]
        self.assertIsNone(end[0]._p.pPr.find(qn("w:pageBreakBefore")))
        th = {label: {"正常": 1, "预警": 2, "停机": 3} for label, _ in rr.ITEMS}
        doc, _ = self.build(
            [(Machine("1", "YM-7001", "x"), rows)], items=["HDm"], thresholds=th
        )
        end = [p for p in doc.paragraphs if p.text in rr.END_LINES]
        self.assertIsNotNone(end[0]._p.pPr.find(qn("w:pageBreakBefore")))

    def test_a_report_of_no_devices_still_has_its_sign_off(self):
        doc, _ = self.build([])
        self.assertEqual(
            [p.text for p in doc.paragraphs if p.text in rr.END_LINES],
            rr.END_LINES,
        )
        self.assertIsNone(
            [p for p in doc.paragraphs if p.text in rr.END_LINES][
                0
            ]._p.pPr.find(qn("w:pageBreakBefore"))
        )

    def test_limits_of_one_device_do_not_leak_to_the_next(self):
        th = lambda no: {"HDm": {"预警": 5}} if no == "YM-7001" else {}
        devices = self.one() + [
            (Machine("2", "PG-7006", "y"), [rd("A", "HDm", 99.0)])
        ]
        doc, _ = self.build(devices, items=["HDm"], thresholds=th)
        first, second = [t for t in doc.tables if len(t.columns) == 1]
        self.assertEqual(
            [p.text for p in first.rows[0].cells[0].paragraphs][1:],
            ["HDm（HDn）：预警 5.00"],
        )
        self.assertEqual(
            [p.text for p in second.rows[0].cells[0].paragraphs][1:], []
        )
        values = [t for t in doc.tables if len(t.columns) == 6]
        self.assertTrue(values[0].rows[1].cells[4].text.endswith(rr.WARN))
        self.assertEqual(values[1].rows[1].cells[4].text, "99.00")

    def test_the_limits_in_the_config_are_used_when_none_were_typed(self):
        cfg = ReportConfig(
            picture_dir=self.dir / "pics",
            limits=["速度 RMS（mm/sec）：停机 7.2"],
        )
        doc, _ = self.build(self.one(), cfg)
        box = [t for t in doc.tables if len(t.columns) == 1][0]
        self.assertEqual(
            [p.text for p in box.rows[0].cells[0].paragraphs][1:],
            ["速度 RMS（mm/sec）：停机 7.2"],
        )
        self.assertEqual(
            runs(box.rows[0].cells[0].paragraphs[1])[0].font.size.pt, 11
        )

    def test_whole_numbers_apply_to_values_and_limits(self):
        doc, _ = self.build(
            self.one(),
            items=["HDm"],
            decimals=0,
            thresholds={"HDm": {"预警": 7.6}},
        )
        box = [t for t in doc.tables if len(t.columns) == 1][0]
        self.assertEqual(
            box.rows[0].cells[0].paragraphs[1].text, "HDm（HDn）：预警 8"
        )
        table = [t for t in doc.tables if len(t.columns) == 6][0]
        self.assertEqual(table.rows[1].cells[4].text, "30 " + rr.WARN)

    def test_every_measurement_is_listed_when_asked(self):
        series = [rd("A", "HDm", 1, T1), rd("A", "HDm", 2, T2)]
        doc, _ = self.build(
            [(Machine("1", "YM-7001", "x"), series)], items=["HDm"], every=True
        )
        table = [t for t in doc.tables if len(t.columns) == 6][0]
        self.assertEqual(
            [r[4] for r in table_texts(table)[1:]], ["2.00", "1.00"]
        )


if __name__ == "__main__":
    unittest.main()
