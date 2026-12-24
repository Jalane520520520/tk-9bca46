import datetime
import unittest
from typing import ClassVar

from spm_report import render_report as rr
from spm_report.model import Reading
from tests.report_support import T1, T2, T3, rd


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
    ITEMS: ClassVar[list] = ["HDm", "HDc"]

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
        rows = rr.table_rows(got, ["HDm"], shows_every_reading=True)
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
            [
                (r[4], r[5])
                for r in rr.table_rows(got, ["HDm"], shows_every_reading=True)
            ],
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
            shows_every_reading=True,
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

    def test_whole_numbers_are_compared_on_two_decimals_not_as_printed(self):
        # P-12 (ticket 49): 6.6 prints 7 but is under the limit 7, so no alarm
        th = {"HDm": {"预警": 7}}
        rows = rr.table_rows(
            [rd("A", "HDm", 6.6)], ["HDm"], decimals=0, thresholds=th
        )
        self.assertEqual(rows[0][4], "7")
        rows = rr.table_rows(
            [rd("A", "HDm", 7.0)], ["HDm"], decimals=0, thresholds=th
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
        rows = rr.table_rows(
            got, ["HDm"], shows_every_reading=True, thresholds=th
        )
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

    def test_limits_print_with_two_decimals_whatever_the_values_use(self):
        th = {"速度 RMS": {"正常": 1, "预警": 4.5, "停机": 7.25}}
        self.assertEqual(
            rr.limit_lines(th, 2),
            ["速度 RMS（mm/sec）：正常 1.00　预警 4.50　停机 7.25"],
        )
        self.assertEqual(
            rr.limit_lines(th, 0),  # limits keep two decimals (Jalane 12-18)
            ["速度 RMS（mm/sec）：正常 1.00　预警 4.50　停机 7.25"],
        )

    def test_a_limit_of_zero_is_written_and_an_empty_one_is_not(self):
        self.assertEqual(
            rr.limit_lines({"HDm": {"正常": 0, "预警": None}}),
            ["HDm（HDn）：正常 0"],
        )
        self.assertEqual(rr.limit_lines({"HDm": {}, "HDc": None}), [])
        self.assertEqual(rr.limit_lines({}), [])


if __name__ == "__main__":
    unittest.main()
