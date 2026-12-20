import datetime
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from spm_report import dates, web_admin, web_form
from spm_report.model import Reading
from spm_report.report_request import Period
from tests.live_app import LiveApp
from tests.web_support import D, F, Web, save_admin_limits, vel


class Days(unittest.TestCase):
    def test_parse_day_accepts_the_documented_spellings(self):
        d = datetime.date(2026, 11, 28)
        for text in (
            "2026/11/28",
            "2026-11-28",
            "2026.11.28",
            "20261128",
            "  2026/11/28  ",
        ):
            with self.subTest(text):
                self.assertEqual(dates.parse_day(text), d)
        self.assertEqual(dates.parse_day("2026/1/5"), datetime.date(2026, 1, 5))
        self.assertEqual(
            dates.parse_day("2026-01-05"), datetime.date(2026, 1, 5)
        )

    def test_parse_day_rejects_anything_else(self):
        for text in (
            "",
            "   ",
            None,
            "2026/13/01",
            "2026/02/30",
            "2026/11",
            "11/28/2026x",
            "abc",
            "2026/11/28/1",
            "2026/1a/28",
            "202611281",
            "2026112",
            "-2026/11/28",
            "2026//28",
        ):
            with self.subTest(text):
                self.assertIsNone(dates.parse_day(text))

    def test_eight_digits_are_year_month_day(self):
        self.assertEqual(dates.parse_day("20260105"), datetime.date(2026, 1, 5))
        self.assertIsNone(dates.parse_day("20261301"))

    def test_show_day_is_always_yyyy_slash_mm_slash_dd(self):
        self.assertEqual(web_form.show_day("2026-11-28"), "2026/11/28")
        self.assertEqual(web_form.show_day("2026/1/5"), "2026/01/05")
        self.assertEqual(web_form.show_day("20261128"), "2026/11/28")

    def test_show_day_leaves_what_it_cannot_read_for_the_person_to_fix(self):
        self.assertEqual(web_form.show_day("明天"), "明天")
        self.assertEqual(web_form.show_day(""), "")
        self.assertEqual(web_form.show_day(None), "")


class Clock(unittest.TestCase):
    def test_accepted_spellings(self):
        for text, want in (
            ("15:30", (15, 30)),
            ("9:30", (9, 30)),
            ("0930", (9, 30)),
            ("930", (9, 30)),
            ("00:00", (0, 0)),
            ("23:59", (23, 59)),
            (" 9:05 ", (9, 5)),
            ("0:00", (0, 0)),
            ("1200", (12, 0)),
        ):
            with self.subTest(text):
                self.assertEqual(dates.parse_clock(text), datetime.time(*want))

    def test_rejected(self):
        for text in (
            "",
            None,
            "24:00",
            "9:60",
            "25:00",
            "12:5",
            "1:5",
            "9",
            "12345",
            "ab:cd",
            "9:30pm",
            "9::30",
            "99:99",
            "12.30",
            "-1:30",
        ):
            with self.subTest(text):
                self.assertIsNone(dates.parse_clock(text))

    def test_last_valid_and_first_invalid_edges(self):
        self.assertEqual(dates.parse_clock("23:59"), datetime.time(23, 59))
        self.assertIsNone(dates.parse_clock("24:59"))
        self.assertIsNone(dates.parse_clock("23:60"))


class InPeriod(unittest.TestCase):
    def _r(self, *stamps):
        return [vel(float(i + 1), s) for i, s in enumerate(stamps)]

    def _kept(self, out):
        return [r.value for r in out if r.measured_at is not None]

    def test_first_and_last_day_are_both_included(self):
        rs = self._r(
            D(2026, 11, 19, 23, 59, 59),
            D(2026, 11, 20, 0, 0, 0),
            D(2026, 11, 25, 23, 59, 59, 999999),
            D(2026, 11, 26, 0, 0, 0),
        )
        out = web_form.in_period(
            rs, Period(datetime.date(2026, 11, 20), datetime.date(2026, 11, 25))
        )
        self.assertEqual(self._kept(out), [2.0, 3.0])

    def test_readings_outside_become_empty_placeholders_that_keep_the_point(
        self,
    ):
        rs = [Reading("P7", "输出端", "速度 RMS", 5.0, "mm/sec", D(2026, 1, 1))]
        out = web_form.in_period(rs, Period(datetime.date(2026, 11, 20), None))
        self.assertEqual(len(out), 1)
        self.assertEqual(
            (out[0].point_no, out[0].point_name, out[0].unit),
            ("P7", "输出端", "mm/sec"),
        )
        self.assertEqual(
            (out[0].technique, out[0].value, out[0].measured_at),
            ("", None, None),
        )

    def test_open_ended_periods(self):
        rs = self._r(D(2026, 11, 10), D(2026, 11, 20), D(2026, 11, 30))
        self.assertEqual(
            self._kept(
                web_form.in_period(
                    rs, Period(datetime.date(2026, 11, 20), None)
                )
            ),
            [2.0, 3.0],
        )
        self.assertEqual(
            self._kept(
                web_form.in_period(
                    rs, Period(None, datetime.date(2026, 11, 20))
                )
            ),
            [1.0, 2.0],
        )
        self.assertEqual(
            self._kept(web_form.in_period(rs, Period(None, None))),
            [1.0, 2.0, 3.0],
        )

    def test_start_time_counts_from_that_minute_on_the_first_day(self):
        rs = self._r(
            D(2026, 11, 20, 9, 59, 59),
            D(2026, 11, 20, 10, 0, 0),
            D(2026, 11, 21, 8, 0, 0),
        )
        out = web_form.in_period(
            rs, Period(datetime.date(2026, 11, 20), None, datetime.time(10, 0))
        )
        self.assertEqual(self._kept(out), [2.0, 3.0])

    def test_end_time_counts_to_the_end_of_that_minute_on_the_last_day(self):
        rs = self._r(
            D(2026, 11, 20, 9, 30, 59, 999999),
            D(2026, 11, 20, 9, 31, 0),
            D(2026, 11, 19, 23, 0, 0),
        )
        out = web_form.in_period(
            rs,
            Period(
                None, datetime.date(2026, 11, 20), None, datetime.time(9, 30)
            ),
        )
        self.assertEqual(self._kept(out), [1.0, 3.0])

    def test_without_a_time_the_whole_end_day_counts(self):
        rs = self._r(D(2026, 11, 20, 23, 59, 59, 999999))
        self.assertEqual(
            self._kept(
                web_form.in_period(
                    rs, Period(None, datetime.date(2026, 11, 20))
                )
            ),
            [1.0],
        )

    def test_start_time_midnight_is_not_the_same_as_no_time_only_by_accident(
        self,
    ):
        rs = self._r(D(2026, 11, 20, 0, 0, 0))
        self.assertEqual(
            self._kept(
                web_form.in_period(
                    rs,
                    Period(
                        datetime.date(2026, 11, 20), None, datetime.time(0, 0)
                    ),
                )
            ),
            [1.0],
        )

    def test_times_do_nothing_without_their_day(self):
        rs = self._r(D(2026, 11, 20, 3, 0), D(2026, 11, 20, 23, 0))
        out = web_form.in_period(
            rs, Period(None, None, datetime.time(12, 0), datetime.time(13, 0))
        )
        self.assertEqual(self._kept(out), [1.0, 2.0])

    def test_a_point_without_a_measurement_time_stays_as_it_is(self):
        placeholder = Reading("P2", "点二", "", None, "", None)
        out = web_form.in_period(
            [placeholder],
            Period(datetime.date(2026, 11, 20), datetime.date(2026, 11, 21)),
        )
        self.assertEqual(out, [placeholder])

    def test_time_zone_is_ignored_when_comparing(self):
        at = datetime.datetime(2026, 11, 20, 9, 0, tzinfo=datetime.timezone.utc)
        out = web_form.in_period(
            [vel(1.0, at)],
            Period(datetime.date(2026, 11, 20), datetime.date(2026, 11, 20)),
        )
        self.assertEqual(self._kept(out), [1.0])

    def test_same_day_start_and_end_times_make_a_window(self):
        rs = self._r(
            D(2026, 11, 20, 8, 59),
            D(2026, 11, 20, 9, 0),
            D(2026, 11, 20, 9, 30),
            D(2026, 11, 20, 9, 31),
        )
        day = datetime.date(2026, 11, 20)
        out = web_form.in_period(
            rs, Period(day, day, datetime.time(9, 0), datetime.time(9, 30))
        )
        self.assertEqual(self._kept(out), [2.0, 3.0])


class Names(unittest.TestCase):
    def test_account_name_rules(self):
        self.assertFalse(web_admin.bad_name("a" * 30))
        self.assertFalse(web_admin.bad_name("测" * 30))
        self.assertTrue(web_admin.bad_name("a" * 31))
        self.assertTrue(web_admin.bad_name("a\nb"))
        self.assertTrue(web_admin.bad_name("a\tb"))
        self.assertTrue(web_admin.bad_name("a\x1fb"))
        self.assertFalse(web_admin.bad_name("a b"))
        self.assertFalse(web_admin.bad_name(""))
        self.assertEqual(
            web_admin.BAD_NAME, "账号名不超过 30 个字符，且不能换行"
        )


class Selection(Web):
    def problem(self, f):
        sel, text = web_form.select(web_form.read_request(f))
        self.assertIsNone(sel)
        return text

    def test_a_database_that_is_not_there_is_an_error_and_never_swapped(self):
        self.assertEqual(
            self.problem(F(db="没有")), "数据库「没有」不存在，请重新选择数据库"
        )

    def test_no_database_chosen(self):
        self.assertEqual(self.problem(F(db="")), "请先选择数据库")
        self.assertEqual(
            self.problem({"machine": ["M-1"], "item": ["速度 RMS"]}),
            "请先选择数据库",
        )

    def test_needs_a_device_and_a_value(self):
        self.assertEqual(
            self.problem(F(machine=())), "请至少选择一台设备和一个测量值"
        )
        self.assertEqual(
            self.problem(F(item=())), "请至少选择一台设备和一个测量值"
        )
        self.assertEqual(
            self.problem(F(machine=(), item=())),
            "请至少选择一台设备和一个测量值",
        )

    def test_values_without_data_are_listed_in_the_order_asked(self):
        got = self.problem(F(item=("速度 RMS", "加速度 Rms", "位移 Rms")))
        self.assertEqual(
            got, "以下测量值无数据：加速度 Rms、位移 Rms，请重新选择"
        )

    def test_a_single_missing_value(self):
        self.assertEqual(
            self.problem(F(item=("HDm",))), "以下测量值无数据：HDm，请重新选择"
        )

    def test_bad_dates_name_the_text_that_was_typed(self):
        self.assertEqual(
            self.problem(F(date_from="2026/13/40")),
            "日期 2026/13/40 格式无效，请按 yyyy/mm/dd 输入",
        )
        self.assertEqual(
            self.problem(F(date_to="明天")),
            "日期 明天 格式无效，请按 yyyy/mm/dd 输入",
        )
        self.assertEqual(
            self.problem(F(date_from="2026/11/01", date_to="x")),
            "日期 x 格式无效，请按 yyyy/mm/dd 输入",
        )

    def test_blank_dates_are_not_errors(self):
        sel, text = web_form.select(
            web_form.read_request(F(date_from="   ", date_to=""))
        )
        self.assertEqual(text, "")
        self.assertFalse(sel.shows_every_reading)

    def test_start_day_after_end_day(self):
        self.assertEqual(
            self.problem(F(date_from="2026/11/26", date_to="2026/11/25")),
            "开始日期不能晚于结束日期",
        )

    def test_same_day_and_a_day_apart_are_fine(self):
        for a, b in (
            ("2026/11/25", "2026/11/25"),
            ("2026/11/24", "2026/11/25"),
        ):
            sel, text = web_form.select(
                web_form.read_request(F(date_from=a, date_to=b))
            )
            self.assertEqual(text, "")
            self.assertIsNotNone(sel)

    def test_bad_time_when_times_are_on(self):
        f = F(date_from="2026/11/25", with_time="1", time_from="25:00")
        self.assertEqual(
            self.problem(f), "时间 25:00 格式无效，请按 24 小时制输入，如 15:30"
        )
        f = F(date_from="2026/11/25", with_time="1", time_to=" 9:99 ")
        self.assertEqual(
            self.problem(f), "时间 9:99 格式无效，请按 24 小时制输入，如 15:30"
        )

    def test_times_are_ignored_while_the_switch_is_off_or_there_is_no_date(
        self,
    ):
        f = F(date_from="2026/11/25", time_from="25:00")
        self.assertEqual(web_form.select(web_form.read_request(f))[1], "")
        f = F(with_time="1", time_from="25:00")
        self.assertEqual(web_form.select(web_form.read_request(f))[1], "")
        f = F(with_time="", date_from="2026/11/25", time_from="25:00")
        self.assertEqual(web_form.select(web_form.read_request(f))[1], "")

    def test_a_time_with_only_an_end_day_still_counts(self):
        f = F(date_to="2026/11/25", with_time="1", time_to="x")
        self.assertEqual(
            self.problem(f), "时间 x 格式无效，请按 24 小时制输入，如 15:30"
        )

    def test_start_time_after_end_time_only_matters_on_the_same_day(self):
        same = F(
            date_from="2026/11/25",
            date_to="2026/11/25",
            with_time="1",
            time_from="10:00",
            time_to="09:00",
        )
        self.assertEqual(self.problem(same), "开始时间不能晚于结束时间")
        apart = F(
            date_from="2026/11/24",
            date_to="2026/11/25",
            with_time="1",
            time_from="10:00",
            time_to="09:00",
        )
        self.assertEqual(web_form.select(web_form.read_request(apart))[1], "")
        equal = F(
            date_from="2026/11/25",
            date_to="2026/11/25",
            with_time="1",
            time_from="09:00",
            time_to="09:00",
        )
        self.assertEqual(web_form.select(web_form.read_request(equal))[1], "")

    def test_midnight_start_time_still_checked_against_the_end_time(self):
        f = F(
            date_from="2026/11/25",
            date_to="2026/11/25",
            with_time="1",
            time_from="00:00",
            time_to="00:00",
        )
        self.assertEqual(web_form.select(web_form.read_request(f))[1], "")

    def test_devices_not_in_the_database_ask_for_a_refresh(self):
        self.assertEqual(
            self.problem(F(machine=("M-1", "X1", "X2"))),
            "设备 X1、X2 不在「db1」里，请刷新页面",
        )
        self.assertEqual(
            self.problem(F(machine=("M-9",))),
            "设备 M-9 不在「db1」里，请刷新页面",
        )

    def test_a_good_selection(self):
        sel, text = web_form.select(
            web_form.read_request(F(machine=("M-2", "M-1")))
        )
        self.assertEqual(text, "")
        self.assertEqual([m.no for m, _ in sel.machines], ["M-1", "M-2"])
        self.assertEqual(sel.items, ["速度 RMS"])
        self.assertEqual((sel.decimals, sel.shows_every_reading), (2, False))
        self.assertEqual(len(sel.machines[0][1]), 2)

    def test_the_other_databases_are_not_asked_for_devices(self):
        web_form.select(web_form.read_request(F()))
        self.assertEqual(self.src.asked, ["db1"])

    def test_decimals_are_zero_only_for_the_integer_choice(self):
        self.assertEqual(
            web_form.select(web_form.read_request(F(decimals="0")))[0].decimals,
            0,
        )
        self.assertEqual(
            web_form.select(web_form.read_request(F(decimals="2")))[0].decimals,
            2,
        )
        self.assertEqual(
            web_form.select(web_form.read_request(F(decimals="1")))[0].decimals,
            2,
        )
        self.assertEqual(
            web_form.select(web_form.read_request(F(decimals="")))[0].decimals,
            2,
        )

    def test_a_period_lists_every_measurement(self):
        self.assertTrue(
            web_form.select(web_form.read_request(F(date_from="2026/11/01")))[
                0
            ].shows_every_reading
        )
        self.assertTrue(
            web_form.select(web_form.read_request(F(date_to="2026/11/30")))[
                0
            ].shows_every_reading
        )
        self.assertFalse(
            web_form.select(web_form.read_request(F()))[0].shows_every_reading
        )

    def test_the_period_trims_readings_to_the_days(self):
        sel, _ = web_form.select(
            web_form.read_request(
                F(date_from="2026/11/22", date_to="2026/11/25")
            )
        )
        got = sel.machines[0][1]
        self.assertEqual([r.value for r in got], [None, 4.0])
        self.assertEqual(got[0].point_no, "P1")

    def test_latest_only_ignores_the_dates(self):
        sel, text = web_form.select(
            web_form.read_request(
                F(date_from="2026/11/22", date_to="2026/11/25", period="latest")
            )
        )
        self.assertEqual(text, "")
        self.assertFalse(sel.shows_every_reading)
        self.assertEqual([r.value for r in sel.machines[0][1]], [3.5, 4.0])

    def test_times_narrow_the_first_and_last_day(self):
        f = F(
            date_from="2026/11/25",
            date_to="2026/11/25",
            with_time="1",
            time_from="09:31",
            time_to="23:00",
        )
        self.assertEqual(
            [
                r.value
                for r in web_form.select(web_form.read_request(f))[0].machines[
                    0
                ][1]
            ],
            [None, None],
        )
        f = F(
            date_from="2026/11/25",
            date_to="2026/11/25",
            with_time="1",
            time_from="09:30",
            time_to="09:30",
        )
        self.assertEqual(
            [
                r.value
                for r in web_form.select(web_form.read_request(f))[0].machines[
                    0
                ][1]
            ],
            [None, 4.0],
        )

    def test_saved_alarm_values_come_along(self):
        save_admin_limits()
        th = web_form.select(web_form.read_request(F()))[0].alarm_values
        self.assertEqual(
            th("M-1")["速度 RMS"], {"正常": 2.8, "预警": 4.5, "停机": 7.2}
        )


class BadFormBody(LiveApp):
    """A form body that is not valid UTF-8 (a normal browser never sends one) gets a 400 reply."""

    def test_a_form_body_that_is_not_utf8_gets_a_400_reply(self):
        for path in ("/generate", "/login", "/estimate"):
            with self.subTest(path):
                got = self.req(
                    "POST", path, who="admin", body=b"fname=\xff\xfe&db=x"
                )
                self.assertEqual(got.status, 400)
                self.assertIn("无法识别", got.text)

    def test_a_normal_body_is_still_read(self):
        got = self.req(
            "POST", "/login", body=b"user=nobody&password=wrong-pass"
        )
        self.assertEqual(got.status, 401)


if __name__ == "__main__":
    unittest.main()
