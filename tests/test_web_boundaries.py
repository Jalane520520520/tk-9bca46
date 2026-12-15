import contextlib
import datetime
import email.message
import http.client
import http.server
import io
import json
import struct
import sys
import tempfile
import threading
import unittest
import zlib
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from spm_report import quick, ui_settings, web
from spm_report.config import ReportConfig, Settings
from spm_report.model import Machine, Reading
from spm_report.sources.sql import DbError

D = datetime.datetime


def png(w, h):
    raw = b"".join(b"\x00" + b"\xff\x00\x00" * w for _ in range(h))

    def chunk(kind, data):
        body = struct.pack(">I", len(data)) + kind + data
        return body + struct.pack(">I", zlib.crc32(kind + data))

    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
        + chunk(b"IDAT", zlib.compress(raw))
        + chunk(b"IEND", b"")
    )


def vel(value, at, point="P1", name="驱动端"):
    return Reading(point, name, "速度 RMS", value, "mm/sec", at)


VELOCITY = [
    {
        "kind": 2,
        "assignment": 2,
        "name": "振动速度",
        "reason": "",
        "values": [
            {
                "key": "k1",
                "label": "速度 RMS",
                "unit": "mm/sec",
                "supported": True,
                "reason": "",
            }
        ],
    }
]


class Src:
    def __init__(self, catalog=None, readings=None, machines=None, bad=()):
        self.machines = machines or {
            "db1": [
                Machine("1", "M-1", "泵一"),
                Machine("2", "M-2", "泵二", "一号站"),
            ],
            "db2": [Machine("9", "M-9", "别库")],
        }
        self.by_no = (
            readings
            if readings is not None
            else {
                "M-1": [
                    vel(3.5, D(2026, 11, 20, 9, 30)),
                    vel(4.0, D(2026, 11, 25, 9, 30)),
                ],
                "M-2": [vel(1.0, D(2026, 11, 25, 9, 30))],
                "M-9": [vel(1.0, D(2026, 11, 25, 9, 30))],
            }
        )
        self.catalog = VELOCITY if catalog is None else catalog
        self.bad = set(bad)
        self.asked = []

    def list_databases(self):
        return list(self.machines)

    def list_machines(self, db):
        self.asked.append(db)
        if db in self.bad:
            raise DbError("没有权限")
        return self.machines[db]

    def readings(self, db, m):
        return self.by_no.get(m.no, [])

    def measurement_catalog(self, db):
        return self.catalog


def F(db="db1", machine=("M-1",), item=("速度 RMS",), **extra):
    f = {"db": [db], "machine": list(machine), "item": list(item)}
    for k, v in extra.items():
        f[k] = v if isinstance(v, list) else [v]
    return f


class Web(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        (self.tmp / "pics").mkdir()
        self.src = Src()
        old = dict(web.STATE)
        web.STATE["source"] = self.src
        web.STATE["settings"] = Settings(output_dir=self.tmp / "out")
        web.STATE.pop("made", None)
        self.addCleanup(lambda: (web.STATE.clear(), web.STATE.update(old)))
        for p in (
            mock.patch.object(ui_settings, "PATH", self.tmp / "ui.json"),
            mock.patch.object(
                web,
                "load_report",
                lambda: ReportConfig(picture_dir=self.tmp / "pics"),
            ),
            mock.patch.object(quick, "last", lambda name: {}),
        ):
            p.start()
            self.addCleanup(p.stop)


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
                self.assertEqual(web.parse_day(text), d)
        self.assertEqual(web.parse_day("2026/1/5"), datetime.date(2026, 1, 5))
        self.assertEqual(web.parse_day("2026-01-05"), datetime.date(2026, 1, 5))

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
                self.assertIsNone(web.parse_day(text))

    def test_eight_digits_are_year_month_day(self):
        self.assertEqual(web.parse_day("20260105"), datetime.date(2026, 1, 5))
        self.assertIsNone(web.parse_day("20261301"))

    def test_show_day_is_always_yyyy_slash_mm_slash_dd(self):
        self.assertEqual(web.show_day("2026-11-28"), "2026/11/28")
        self.assertEqual(web.show_day("2026/1/5"), "2026/01/05")
        self.assertEqual(web.show_day("20261128"), "2026/11/28")

    def test_show_day_leaves_what_it_cannot_read_for_the_person_to_fix(self):
        self.assertEqual(web.show_day("明天"), "明天")
        self.assertEqual(web.show_day(""), "")
        self.assertEqual(web.show_day(None), "")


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
                self.assertEqual(web.parse_clock(text), datetime.time(*want))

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
                self.assertIsNone(web.parse_clock(text))

    def test_last_valid_and_first_invalid_edges(self):
        self.assertEqual(web.parse_clock("23:59"), datetime.time(23, 59))
        self.assertIsNone(web.parse_clock("24:59"))
        self.assertIsNone(web.parse_clock("23:60"))


class Period(unittest.TestCase):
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
        out = web.in_period(
            rs, datetime.date(2026, 11, 20), datetime.date(2026, 11, 25)
        )
        self.assertEqual(self._kept(out), [2.0, 3.0])

    def test_readings_outside_become_empty_placeholders_that_keep_the_point(
        self,
    ):
        rs = [Reading("P7", "输出端", "速度 RMS", 5.0, "mm/sec", D(2026, 1, 1))]
        out = web.in_period(rs, datetime.date(2026, 11, 20), None)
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
            self._kept(web.in_period(rs, datetime.date(2026, 11, 20), None)),
            [2.0, 3.0],
        )
        self.assertEqual(
            self._kept(web.in_period(rs, None, datetime.date(2026, 11, 20))),
            [1.0, 2.0],
        )
        self.assertEqual(
            self._kept(web.in_period(rs, None, None)), [1.0, 2.0, 3.0]
        )

    def test_start_time_counts_from_that_minute_on_the_first_day(self):
        rs = self._r(
            D(2026, 11, 20, 9, 59, 59),
            D(2026, 11, 20, 10, 0, 0),
            D(2026, 11, 21, 8, 0, 0),
        )
        out = web.in_period(
            rs, datetime.date(2026, 11, 20), None, datetime.time(10, 0)
        )
        self.assertEqual(self._kept(out), [2.0, 3.0])

    def test_end_time_counts_to_the_end_of_that_minute_on_the_last_day(self):
        rs = self._r(
            D(2026, 11, 20, 9, 30, 59, 999999),
            D(2026, 11, 20, 9, 31, 0),
            D(2026, 11, 19, 23, 0, 0),
        )
        out = web.in_period(
            rs, None, datetime.date(2026, 11, 20), None, datetime.time(9, 30)
        )
        self.assertEqual(self._kept(out), [1.0, 3.0])

    def test_without_a_time_the_whole_end_day_counts(self):
        rs = self._r(D(2026, 11, 20, 23, 59, 59, 999999))
        self.assertEqual(
            self._kept(web.in_period(rs, None, datetime.date(2026, 11, 20))),
            [1.0],
        )

    def test_start_time_midnight_is_not_the_same_as_no_time_only_by_accident(
        self,
    ):
        rs = self._r(D(2026, 11, 20, 0, 0, 0))
        self.assertEqual(
            self._kept(
                web.in_period(
                    rs, datetime.date(2026, 11, 20), None, datetime.time(0, 0)
                )
            ),
            [1.0],
        )

    def test_times_do_nothing_without_their_day(self):
        rs = self._r(D(2026, 11, 20, 3, 0), D(2026, 11, 20, 23, 0))
        out = web.in_period(
            rs, None, None, datetime.time(12, 0), datetime.time(13, 0)
        )
        self.assertEqual(self._kept(out), [1.0, 2.0])

    def test_a_point_without_a_measurement_time_stays_as_it_is(self):
        placeholder = Reading("P2", "点二", "", None, "", None)
        out = web.in_period(
            [placeholder],
            datetime.date(2026, 11, 20),
            datetime.date(2026, 11, 21),
        )
        self.assertEqual(out, [placeholder])

    def test_time_zone_is_ignored_when_comparing(self):
        at = datetime.datetime(2026, 11, 20, 9, 0, tzinfo=datetime.timezone.utc)
        out = web.in_period(
            [vel(1.0, at)],
            datetime.date(2026, 11, 20),
            datetime.date(2026, 11, 20),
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
        out = web.in_period(
            rs, day, day, datetime.time(9, 0), datetime.time(9, 30)
        )
        self.assertEqual(self._kept(out), [2.0, 3.0])


class Names(unittest.TestCase):
    def test_account_name_rules(self):
        self.assertFalse(web._bad_name("a" * 30))
        self.assertFalse(web._bad_name("测" * 30))
        self.assertTrue(web._bad_name("a" * 31))
        self.assertTrue(web._bad_name("a\nb"))
        self.assertTrue(web._bad_name("a\tb"))
        self.assertTrue(web._bad_name("a\x1fb"))
        self.assertFalse(web._bad_name("a b"))
        self.assertFalse(web._bad_name(""))
        self.assertEqual(web.BAD_NAME, "账号名不超过 30 个字符，且不能换行")


class Selection(Web):
    def problem(self, f):
        sel, text = web.selection(f)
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
        sel, text = web.selection(F(date_from="   ", date_to=""))
        self.assertEqual(text, "")
        self.assertFalse(sel[3])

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
            sel, text = web.selection(F(date_from=a, date_to=b))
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
        self.assertEqual(web.selection(f)[1], "")
        f = F(with_time="1", time_from="25:00")
        self.assertEqual(web.selection(f)[1], "")
        f = F(with_time="", date_from="2026/11/25", time_from="25:00")
        self.assertEqual(web.selection(f)[1], "")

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
        self.assertEqual(web.selection(apart)[1], "")
        equal = F(
            date_from="2026/11/25",
            date_to="2026/11/25",
            with_time="1",
            time_from="09:00",
            time_to="09:00",
        )
        self.assertEqual(web.selection(equal)[1], "")

    def test_midnight_start_time_still_checked_against_the_end_time(self):
        f = F(
            date_from="2026/11/25",
            date_to="2026/11/25",
            with_time="1",
            time_from="00:00",
            time_to="00:00",
        )
        self.assertEqual(web.selection(f)[1], "")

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
        sel, text = web.selection(F(machine=("M-2", "M-1")))
        self.assertEqual(text, "")
        devices, items, decimals, every, thresholds = sel
        self.assertEqual([m.no for m, _ in devices], ["M-1", "M-2"])
        self.assertEqual(items, ["速度 RMS"])
        self.assertEqual((decimals, every), (2, False))
        self.assertEqual(len(devices[0][1]), 2)

    def test_the_other_databases_are_not_asked_for_devices(self):
        web.selection(F())
        self.assertEqual(self.src.asked, ["db1"])

    def test_decimals_are_zero_only_for_the_integer_choice(self):
        self.assertEqual(web.selection(F(decimals="0"))[0][2], 0)
        self.assertEqual(web.selection(F(decimals="2"))[0][2], 2)
        self.assertEqual(web.selection(F(decimals="1"))[0][2], 2)
        self.assertEqual(web.selection(F(decimals=""))[0][2], 2)

    def test_a_period_lists_every_measurement(self):
        self.assertTrue(web.selection(F(date_from="2026/11/01"))[0][3])
        self.assertTrue(web.selection(F(date_to="2026/11/30"))[0][3])
        self.assertFalse(web.selection(F())[0][3])

    def test_the_period_trims_readings_to_the_days(self):
        sel, _ = web.selection(F(date_from="2026/11/22", date_to="2026/11/25"))
        got = sel[0][0][1]
        self.assertEqual([r.value for r in got], [None, 4.0])
        self.assertEqual(got[0].point_no, "P1")

    def test_latest_only_ignores_the_dates(self):
        sel, text = web.selection(
            F(date_from="2026/11/22", date_to="2026/11/25", period="latest")
        )
        self.assertEqual(text, "")
        self.assertFalse(sel[3])
        self.assertEqual([r.value for r in sel[0][0][1]], [3.5, 4.0])

    def test_times_narrow_the_first_and_last_day(self):
        f = F(
            date_from="2026/11/25",
            date_to="2026/11/25",
            with_time="1",
            time_from="09:31",
            time_to="23:00",
        )
        self.assertEqual(
            [r.value for r in web.selection(f)[0][0][0][1]], [None, None]
        )
        f = F(
            date_from="2026/11/25",
            date_to="2026/11/25",
            with_time="1",
            time_from="09:30",
            time_to="09:30",
        )
        self.assertEqual(
            [r.value for r in web.selection(f)[0][0][0][1]], [None, 4.0]
        )

    def test_saved_alarm_values_come_along(self):
        th = web.selection(F())[0][4]
        self.assertEqual(
            th("M-1")["速度 RMS"], {"正常": 2.8, "预警": 4.5, "停机": 7.2}
        )


class Thresholds(Web):
    def test_a_device_with_its_own_numbers_uses_them_and_the_rest_use_the_shared_set(
        self,
    ):
        th = web.Thresholds({"all": 1}, {"M-1": {"own": 2}})
        self.assertEqual(th("M-1"), {"own": 2})
        self.assertEqual(th("M-2"), {"all": 1})
        self.assertEqual((th.glob, th.per), ({"all": 1}, {"M-1": {"own": 2}}))

    def test_nothing_in_the_form_means_what_was_saved(self):
        ui = ui_settings.load()
        ui["device_thresholds"] = {"M-1": {"速度 RMS": {"正常": 1.0}}}
        ui_settings.save(ui)
        th = web.form_thresholds({})
        self.assertEqual(th("M-1")["速度 RMS"], {"正常": 1.0})
        self.assertEqual(
            th("M-2")["速度 RMS"], {"正常": 2.8, "预警": 4.5, "停机": 7.2}
        )

    def test_the_window_numbers_win_over_the_saved_ones(self):
        got = json.dumps(
            {
                "": {"速度 RMS": {"正常": "1", "预警": "2", "停机": "3"}},
                "M-1": {"速度 RMS": {"停机": "9.5"}},
            }
        )
        th = web.form_thresholds({"th_all": [got]})
        self.assertEqual(
            th("M-2")["速度 RMS"], {"正常": 1.0, "预警": 2.0, "停机": 3.0}
        )
        self.assertEqual(th("M-1")["速度 RMS"], {"停机": 9.5})
        self.assertEqual(th("M-1")["HDm"], {})

    def test_not_numbers_are_dropped(self):
        got = json.dumps(
            {"": {"速度 RMS": {"正常": "abc", "预警": "nan", "停机": "inf"}}}
        )
        th = web.form_thresholds({"th_all": [got]})
        self.assertEqual(th("M-5")["速度 RMS"], {})

    def test_unreadable_window_data_keeps_what_was_saved(self):
        for bad in ("{oops", "[1,2]", "5", '"x"'):
            with self.subTest(bad):
                th = web.form_thresholds({"th_all": [bad]})
                self.assertEqual(
                    th("M-1")["速度 RMS"],
                    {"正常": 2.8, "预警": 4.5, "停机": 7.2},
                )
                self.assertEqual(th.per, {})

    def test_an_empty_window_value_clears_nothing_extra(self):
        th = web.form_thresholds({"th_all": [""]})
        self.assertEqual(
            th("M-1")["速度 RMS"], {"正常": 2.8, "预警": 4.5, "停机": 7.2}
        )

    def test_a_blank_device_key_is_not_a_device(self):
        got = json.dumps({"": {}, "M-1": {"速度 RMS": {"正常": 1}}})
        th = web.form_thresholds({"th_all": [got]})
        self.assertEqual(list(th.per), ["M-1"])

    def test_device_keys_are_cut_at_128_characters_and_non_tables_ignored(self):
        got = json.dumps(
            {"x" * 200: {"速度 RMS": {"正常": 1}}, "M-2": "no", "M-3": []}
        )
        th = web.form_thresholds({"th_all": [got]})
        self.assertEqual(list(th.per), ["x" * 128])

    def test_one_table_in_an_old_window_is_the_shared_set(self):
        f = {
            "title": ["x"],
            "th|速度 RMS|正常": ["5"],
            "th|速度 RMS|预警": [""],
            "th|速度 RMS|停机": ["abc"],
        }
        th = web.form_thresholds(f)
        self.assertEqual(th.glob["速度 RMS"], {"正常": 5.0})
        self.assertEqual(th.per, {})

    def test_a_form_without_title_or_th_all_does_not_touch_the_saved_numbers(
        self,
    ):
        th = web.form_thresholds({"th|速度 RMS|正常": ["5"]})
        self.assertEqual(th.glob["速度 RMS"]["正常"], 2.8)


class Estimate(Web):
    def test_pages_for_one_and_for_several_devices(self):
        self.assertEqual(
            web.estimate_text(F()),
            {"text": "预计 1 页", "warn": False, "total": 1},
        )
        got = web.estimate_text(F(machine=("M-1", "M-2")))
        self.assertEqual(
            got,
            {
                "text": "预计 2 页（M-1 1 页，M-2 1 页）",
                "warn": False,
                "total": 2,
            },
        )

    def test_a_problem_becomes_the_text_with_no_pages(self):
        self.assertEqual(
            web.estimate_text(F(db="")),
            {"text": "预计页数：请先选择数据库", "warn": False, "total": 0},
        )
        self.assertEqual(
            web.estimate_text(F(machine=())),
            {
                "text": "预计页数：请至少选择一台设备和一个测量值",
                "warn": False,
                "total": 0,
            },
        )

    def test_more_pages_than_the_warning_limit_adds_the_reminder(self):
        with mock.patch.object(web, "PAGE_WARN", 1):
            got = web.estimate_text(F(machine=("M-1", "M-2")))
        self.assertTrue(got["warn"])
        self.assertEqual(
            got["text"],
            "预计 2 页（M-1 1 页，M-2 1 页）。超过 1 页，打印前请确认",
        )

    def test_exactly_the_limit_is_still_fine(self):
        with mock.patch.object(web, "PAGE_WARN", 2):
            got = web.estimate_text(F(machine=("M-1", "M-2")))
        self.assertFalse(got["warn"])
        self.assertEqual(got["text"], "预计 2 页（M-1 1 页，M-2 1 页）")

    def test_the_limit_is_ten_pages(self):
        self.assertEqual(web.PAGE_WARN, 10)

    def test_a_long_period_runs_over_ten_pages_and_warns(self):
        many = [
            vel(1.0 + i / 100, D(2026, 11, 1) + datetime.timedelta(hours=i))
            for i in range(700)
        ]
        self.src.by_no["M-1"] = many
        got = web.estimate_text(F(date_from="2026/11/01", date_to="2026/12/31"))
        self.assertGreater(got["total"], 10)
        self.assertTrue(got["warn"])
        self.assertTrue(got["text"].endswith("。超过 10 页，打印前请确认"))
        self.assertTrue(got["text"].startswith(f"预计 {got['total']} 页"))


class HasMachine(Web):
    def test_found_in_the_page_database_or_any_other(self):
        self.assertTrue(web._has_machine(self.src, "M-1", "db1"))
        self.assertTrue(web._has_machine(self.src, "M-9", "db1"))
        self.assertTrue(web._has_machine(self.src, "M-9"))
        self.assertFalse(web._has_machine(self.src, "M-77", "db1"))

    def test_the_page_database_is_asked_first(self):
        web._has_machine(self.src, "M-9", "db2")
        self.assertEqual(self.src.asked, ["db2"])
        self.src.asked.clear()
        web._has_machine(self.src, "M-1", "db1")
        self.assertEqual(self.src.asked, ["db1"])

    def test_the_other_databases_are_asked_once_each(self):
        web._has_machine(self.src, "none", "db2")
        self.assertEqual(self.src.asked, ["db2", "db1"])

    def test_a_database_that_cannot_be_read_is_skipped(self):
        self.src.bad = {"db1"}
        self.assertTrue(web._has_machine(self.src, "M-9", "db1"))
        self.assertFalse(web._has_machine(self.src, "M-1", "db1"))

    def test_names_that_could_leave_the_picture_folder_are_refused(self):
        for no in (
            "",
            "a/b",
            "a\\b",
            "a:b",
            "a*b",
            "a?b",
            'a"b',
            "a<b",
            "a>b",
            "a|b",
            "..",
            "x..y",
        ):
            with self.subTest(no):
                self.assertFalse(web._has_machine(self.src, no, "db1"))
        self.assertEqual(self.src.asked, [])

    def test_a_name_with_a_dot_or_space_is_fine(self):
        self.src.machines["db1"].append(Machine("3", "A 1.2", "x"))
        self.assertTrue(web._has_machine(self.src, "A 1.2", "db1"))


class TechniqueNames(unittest.TestCase):
    def test_reads_the_database_names(self):
        class S:
            def techniques(self, db):
                return {2: "振动速度 " + db}

        self.assertEqual(web.technique_names(S(), "d"), {2: "振动速度 d"})

    def test_a_source_without_names_or_a_read_error_gives_nothing(self):
        class Boom:
            def techniques(self, db):
                raise RuntimeError("x")

        self.assertEqual(web.technique_names(object(), "d"), {})
        self.assertEqual(web.technique_names(Boom(), "d"), {})

    def test_no_database_asks_nothing(self):
        class S:
            def techniques(self, db):
                raise AssertionError("must not be asked")

        self.assertEqual(web.technique_names(S(), ""), {})

    def test_fallback_names(self):
        self.assertEqual(
            web.FALLBACK_TECH, {1: "HDm/HDc", 2: "振动速度", 4: "高清包络值"}
        )


class Echoes(unittest.TestCase):
    def test_what_is_a_repeat(self):
        yes = [
            ("", "振动速度", []),
            ("振动速度", "振动速度", []),
            ("HDm/HDc", "冲击脉冲", ["HDm", "HDc"]),
            ("高清包络值", "高清包络", ["HDrp"]),
            ("高清包络", "高清包络", []),
            ("HDm、HDc", "x", ["HDm", "HDc"]),
            ("HDm，HDc", "x", ["HDm", "HDc"]),
            ("HDm,HDc", "x", ["HDm", "HDc"]),
            ("  ", "x", []),
            ("振动速度测量值", "振动速度", []),
            ("振动速度技术", "振动速度", []),
            ("速度 -", "速度", []),
            ("x", "", []),
            ("振动速度 /", "振动速度", []),
        ]
        for name, tech, labels in yes:
            with self.subTest((name, tech)):
                self.assertTrue(web._echoes_group(name, tech, labels))

    def test_what_is_worth_showing(self):
        no = [
            ("现场一号线", "振动速度", ["速度 RMS"]),
            ("HDm/LR", "冲击脉冲", ["HDm", "HDc"]),
            ("振动速度（备用）", "振动速度", []),
            ("HDm/HDc", "x", ["HDm"]),
            ("高清包络二", "高清包络", []),
        ]
        for name, tech, labels in no:
            with self.subTest((name, tech)):
                self.assertFalse(web._echoes_group(name, tech, labels))

    def test_the_slash_variants_are_split_into_labels(self):
        self.assertTrue(web._echoes_group("A/B", "x", ["A", "B"]))
        self.assertFalse(web._echoes_group("A/B", "x", ["A"]))
        self.assertFalse(web._echoes_group("A/C", "x", ["A", "B"]))


class Catalog(Web):
    def test_the_source_catalog_is_used_as_given(self):
        self.assertIs(web.measurement_catalog(self.src, "db1"), VELOCITY)

    def test_an_older_source_builds_groups_from_its_technique_names(self):
        class Old:
            def techniques(self, db):
                return {2: "振动速度"}

        got = web.measurement_catalog(Old(), "d")
        self.assertEqual([g["name"] for g in got], ["振动速度"])
        self.assertIn("速度 RMS", [v["label"] for v in got[0]["values"]])
        self.assertEqual(web.measurement_catalog(object(), "d"), [])

    def test_items_are_the_supported_values_with_their_unit(self):
        self.assertEqual(
            web.measurement_items(self.src, "db1"), [("速度 RMS", "mm/sec")]
        )

    def test_unsupported_values_are_not_offered_and_the_first_unit_wins(self):
        self.src.catalog = [
            {
                "kind": 2,
                "assignment": 2,
                "name": "a",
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
                        "supported": False,
                        "reason": "不支持",
                    },
                ],
            },
            {
                "kind": 2,
                "assignment": 3,
                "name": "b",
                "reason": "",
                "values": [
                    {
                        "key": "3",
                        "label": "速度 RMS",
                        "unit": "in/s",
                        "supported": True,
                        "reason": "",
                    },
                    {
                        "key": "4",
                        "label": "HDrp",
                        "unit": "dB",
                        "supported": True,
                        "reason": "",
                    },
                ],
            },
        ]
        self.assertEqual(
            web.measurement_items(self.src, "db1"),
            [("速度 RMS", "mm/sec"), ("HDrp", "dB")],
        )

    def test_has_data(self):
        m1, m2 = self.src.machines["db1"]
        self.assertTrue(web.has_data(self.src, "db1", m1))
        self.src.by_no["M-2"] = [Reading("P1", "x", "", None, "", None)]
        self.assertFalse(web.has_data(self.src, "db1", m2))
        self.src.by_no["M-2"] = []
        self.assertFalse(web.has_data(self.src, "db1", m2))
        self.src.by_no["M-2"] = [
            Reading("P1", "x", "", None, "", None),
            vel(0.0, D(2026, 1, 1)),
        ]
        self.assertTrue(web.has_data(self.src, "db1", m2))


class PictureBox(Web):
    def box(self, no="M-1"):
        return web._picture_box(
            Machine("1", no, "泵"),
            ReportConfig(picture_dir=self.tmp / "pics"),
            0,
            "db1",
        )

    def test_no_picture_shows_the_placeholder(self):
        self.assertEqual(
            self.box(), "<div class=ph style='top:2.33cm'>［测点图位置］</div>"
        )

    def test_a_wide_picture_fills_the_width_and_is_centred(self):
        (self.tmp / "pics" / "M-1.png").write_bytes(png(40, 10))
        self.assertEqual(
            self.box(),
            "<img src='/picture?m=M-1&db=db1' style='left:4.700cm;top:1.500cm;"
            "width:8.000cm;height:2.000cm'>",
        )

    def test_a_tall_picture_is_cut_down_to_the_five_centimetre_height(self):
        (self.tmp / "pics" / "M-1.png").write_bytes(png(10, 40))
        self.assertEqual(
            self.box(),
            "<img src='/picture?m=M-1&db=db1' style='left:8.075cm;top:0.000cm;"
            "width:1.250cm;height:5.000cm'>",
        )

    def test_a_picture_exactly_eight_by_five_keeps_its_size(self):
        (self.tmp / "pics" / "M-1.png").write_bytes(png(80, 50))
        self.assertIn("width:8.000cm;height:5.000cm", self.box())

    def test_tif_cannot_be_shown_in_the_browser(self):
        (self.tmp / "pics" / "M-1.tif").write_bytes(b"II*\x00")
        self.assertEqual(
            self.box(),
            "<div class=ph style='top:2.33cm'>［TIF 图片无法在此预览，不影响报告输出］</div>",
        )
        (self.tmp / "pics" / "M-1.tif").unlink()
        (self.tmp / "pics" / "M-1.TIFF").write_bytes(b"II*\x00")
        self.assertIn("TIF 图片无法在此预览", self.box())

    def test_a_broken_picture_asks_for_a_new_upload(self):
        (self.tmp / "pics" / "M-1.png").write_bytes(b"not a picture")
        self.assertEqual(
            self.box(),
            "<div class=ph style='top:2.33cm'>［测点图无法读取，请重新上传］</div>",
        )

    def test_the_address_is_url_quoted_and_carries_the_database(self):
        (self.tmp / "pics" / "A B.png").write_bytes(png(40, 10))
        self.assertIn("src='/picture?m=A%20B&db=db1'", self.box("A B"))
        got = web._picture_box(
            Machine("1", "A B", "泵"),
            ReportConfig(picture_dir=self.tmp / "pics"),
            0,
        )
        self.assertIn("src='/picture?m=A%20B&db='", got)


class Preview(Web):
    NOW = D(2026, 12, 1, 8, 5)

    def pv(self, f=None, **kw):
        return web.preview_data(
            f or F(machine=("M-1", "M-2")), now=self.NOW, **kw
        )

    def test_a_problem_is_shown_as_a_hint_and_nothing_else(self):
        self.assertEqual(
            self.pv(F(db="")),
            {
                "html": "<div class=hint>请先选择数据库</div>",
                "total": 0,
                "text": "请先选择数据库",
                "warn": False,
                "per": {},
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
        for col in web.COLS:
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
        h = self.pv(F())["html"]
        self.assertIn(
            ">速度 RMS（mm/sec）：正常 2.80　预警 4.50　停机 7.20<", h
        )
        self.assertIn("<div class=box style='height:5.500cm'>", h)
        self.assertIn("top:5.070cm", h)

    def test_the_limit_numbers_follow_the_decimal_setting(self):
        h = self.pv(F(decimals="0"))["html"]
        self.assertIn(">速度 RMS（mm/sec）：正常 3　预警 5　停机 7<", h)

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
        self.src.by_no["M-1"] = [vel(7.5, D(2026, 11, 25, 9, 30))]
        h = self.pv(F())["html"]
        self.assertIn(web.WARN_HTML, h)
        self.assertIn(">7.50 <span", h)
        self.src.by_no["M-1"] = [vel(0.5, D(2026, 11, 25, 9, 30))]
        self.assertNotIn(web.WARN_HTML, self.pv(F())["html"])
        self.assertNotIn(web.WARN, self.pv(F())["html"])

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
        for line in web.END_LINES:
            self.assertEqual(h.count(line), 1)
        self.assertGreater(h.index(web.END_LINES[0]), h.index("data-n=2"))
        self.assertIn(f"top:{web.END_TOP:.3f}cm", h)
        self.assertIn(f"top:{web.END_TOP + 0.76:.3f}cm", h)
        self.assertIn(f"top:{web.END_TOP + 1.52:.3f}cm", h)

    def test_only_the_first_thirty_pages_are_drawn(self):
        self.assertEqual(web.PREVIEW_MAX_PAGES, 30)
        with mock.patch.object(web, "PREVIEW_MAX_PAGES", 1):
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
        with mock.patch.object(web, "PREVIEW_MAX_PAGES", 2):
            self.assertNotIn("预览仅显示", self.pv()["html"])

    def test_the_page_warning(self):
        with mock.patch.object(web, "PAGE_WARN", 1):
            got = self.pv()
        self.assertTrue(got["warn"])
        self.assertEqual(got["text"], "超过 1 页，打印前请确认")
        with mock.patch.object(web, "PAGE_WARN", 2):
            self.assertFalse(self.pv()["warn"])

    def test_without_now_the_current_time_is_printed(self):
        got = web.preview_data(F())
        stamp = D.now().strftime("%Y-%m-%d")
        self.assertIn("打印时间：" + stamp, got["html"])


class DeviceRows(Web):
    def section(self, db="db1", form=None, role="admin", src=None):
        return web._db_section(src or self.src, db, form, role)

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


class Pages(unittest.TestCase):
    def test_page_wraps_a_body_with_title_and_style(self):
        got = web.page("<p>x</p>", "标题").decode("utf-8")
        self.assertTrue(
            got.startswith(
                "<!doctype html><html lang=zh-CN><head><meta charset=utf-8><title>标题</title>"
            )
        )
        self.assertIn("<body class=''><p>x</p></body></html>", got)
        self.assertIn(web.CSS, got)
        self.assertNotIn(web.QUICK_CSS, got)
        self.assertIn(
            "<title>振动测量报告</title>", web.page("x").decode("utf-8")
        )

    def test_the_main_screen_gets_the_extra_style(self):
        got = web.page("x", cls="app").decode("utf-8")
        self.assertIn(web.QUICK_CSS, got)
        self.assertIn("<body class='app'>", got)

    def test_login_page(self):
        got = web.login_page().decode("utf-8")
        self.assertIn("<h1>振动测量报告</h1>", got)
        self.assertIn("action=/login", got)
        self.assertIn(f"版本 {web.__version__}", got)
        self.assertIn("href=/forgot>忘记管理员密码", got)
        self.assertIn("<body class='login'>", got)
        self.assertNotIn("class=err", got)
        self.assertNotIn("class=okmsg", got)

    def test_login_error_and_ok_messages_are_escaped(self):
        got = web.login_page(error="账号<b>错").decode("utf-8")
        self.assertIn("<div class=err>账号&lt;b&gt;错</div>", got)
        got = web.login_page(ok="已重设<i>").decode("utf-8")
        self.assertIn("<div class=okmsg>已重设&lt;i&gt;</div>", got)
        self.assertNotIn("class=err", got)
        both = web.login_page(error="e", ok="o").decode("utf-8")
        self.assertIn("class=okmsg", both)
        self.assertNotIn("class=err", both)

    def test_forgot_page_shows_the_machine_code(self):
        with mock.patch.object(web, "_machine", lambda: "AAAA-<1>"):
            got = web.forgot_page().decode("utf-8")
        self.assertIn("<h1>重设管理员密码</h1>", got)
        self.assertIn("机器码：<b>AAAA-&lt;1&gt;</b>", got)
        self.assertIn("action=/forgot", got)
        self.assertIn("href=/>返回登录", got)
        self.assertNotIn("class=err", got)
        with mock.patch.object(web, "_machine", lambda: "X"):
            self.assertIn(
                "<div class=err>证书 &lt;不对&gt;</div>",
                web.forgot_page("证书 <不对>").decode("utf-8"),
            )

    def test_machine_code_comes_from_the_licence_module(self):
        from spm_report import license as lic

        with mock.patch.object(lic, "machine_code", lambda: "CCCC-3333"):
            self.assertEqual(web._machine(), "CCCC-3333")

    def test_setup_page(self):
        got = web.setup_page().decode("utf-8")
        self.assertIn("<h1>设置管理员密码</h1>", got)
        self.assertIn(
            "首次使用，请为管理员账号 admin 设置密码（至少 6 位）", got
        )
        self.assertIn("action=/setup", got)
        self.assertNotIn("class=err", got)
        self.assertIn(
            "<div class=err>两次不一样 &amp;</div>",
            web.setup_page("两次不一样 &").decode("utf-8"),
        )

    def test_back_to_get_rewrites_the_address_bar(self):
        body = b"<html><body>x</body></html>"
        for path, home in (
            ("/generate", "/"),
            ("/admin/save", "/admin"),
            ("/admin", "/admin"),
            ("/db/test", "/db"),
            ("/db", "/db"),
            ("/pictures/upload", "/pictures"),
            ("/pictures", "/pictures"),
            ("/administrator", "/"),
            ("/dbx", "/"),
            ("/x?next=/admin", "/"),
        ):
            with self.subTest(path):
                got = web._back_to_get(path, body)
                self.assertEqual(
                    got,
                    f"<html><body>x<script>history.replaceState(null,'','{home}')</script></body></html>".encode(),
                )

    def test_back_to_get_without_a_body_tag_still_closes_the_page(self):
        got = web._back_to_get("/generate", b"<html>x</html>")
        self.assertEqual(
            got,
            b"<html>x<script>history.replaceState(null,'','/')</script></html>",
        )

    def test_database_down_page(self):
        admin = web._db_down_page(("admin", "admin"), "连不上 <库>").decode(
            "utf-8"
        )
        self.assertIn(
            "<h2>无法连接到数据库</h2><div class=err>连不上 &lt;库&gt;</div>",
            admin,
        )
        self.assertIn(
            "<a href=/>重试</a> · <a href=/db>修改数据库连接</a>", admin
        )
        op = web._db_down_page(("op", "operator"), "x").decode("utf-8")
        self.assertIn("<a href=/>重试</a>（请联系管理员检查数据库连接）", op)
        self.assertNotIn("/db", op)
        none = web._db_down_page(None, "x").decode("utf-8")
        self.assertIn("（请联系管理员检查数据库连接）", none)


class DbForm(Web):
    def test_db_values_remote_and_local(self):
        got = web._db_values(
            {
                "mode": ["远端"],
                "host": [" 10.0.0.5 "],
                "port": [" 1444 "],
                "auth": ["windows"],
                "user": [" sa "],
                "password": ["p w"],
            }
        )
        self.assertEqual(
            got,
            {
                "模式": "远端",
                "主机": "10.0.0.5",
                "端口": "1444",
                "登录方式": "windows",
                "账号": "sa",
                "密码": "p w",
            },
        )
        got = web._db_values(
            {"mode": ["本机"], "host": [".\\SQLEXPRESS"], "port": ["1444"]}
        )
        self.assertEqual(
            got,
            {
                "模式": "本机",
                "主机": ".\\SQLEXPRESS",
                "端口": "",
                "登录方式": "sql",
                "账号": "",
                "密码": "",
            },
        )

    def test_remote_port_defaults_to_1433(self):
        self.assertEqual(
            web._db_values({"mode": ["远端"], "host": ["h"]})["端口"], "1433"
        )
        self.assertEqual(web._db_values({})["模式"], "本机")
        self.assertEqual(web._db_values({"mode": ["其他"]})["模式"], "本机")

    def test_an_empty_password_keeps_the_saved_one(self):
        self.assertEqual(web._db_values({}, "old")["密码"], "old")
        self.assertEqual(
            web._db_values({"password": [""]}, "old")["密码"], "old"
        )
        self.assertEqual(
            web._db_values({"password": ["new"]}, "old")["密码"], "new"
        )
        self.assertEqual(
            web._db_values({"password": [" new "]}, "old")["密码"], " new "
        )

    def test_other_auth_values_mean_sql(self):
        self.assertEqual(web._db_values({"auth": ["x"]})["登录方式"], "sql")
        self.assertEqual(
            web._db_values({"auth": ["windows"]})["登录方式"], "windows"
        )

    def test_connection_page_defaults_to_this_machine_and_sql_login(self):
        got = web.db_page(("admin", "admin")).decode("utf-8")
        self.assertIn("<input type=radio name=mode value=本机 checked>", got)
        self.assertIn("<input type=radio name=mode value=远端>", got)
        self.assertIn("<option value=sql selected>", got)
        self.assertIn("<option value=windows>", got)
        self.assertIn("value='1433'", got)
        self.assertIn(
            'formaction=/db/save disabled title="请先测试连接，连接成功后方可保存"',
            got,
        )
        self.assertNotIn("class=chip", got)

    def test_saving_is_allowed_only_after_a_good_test(self):
        got = web.db_page(
            ("admin", "admin"), tested=True, found=["库<1>", "库2"]
        ).decode("utf-8")
        self.assertIn("<button class=go formaction=/db/save>保存</button>", got)
        self.assertIn(
            "<span class=chip>库&lt;1&gt;</span><span class=chip>库2</span>",
            got,
        )
        self.assertIn("<label>能看到的库</label>", got)

    def test_page_shows_what_was_saved(self):
        web.STATE["settings"] = Settings(
            mode="远端",
            host="srv",
            port="1444",
            auth="windows",
            user="u<1>",
            password="x",
        )
        got = web.db_page(("admin", "admin")).decode("utf-8")
        self.assertIn("<input type=radio name=mode value=远端 checked>", got)
        self.assertIn("name=host value='srv'", got)
        self.assertIn("name=port value='1444'", got)
        self.assertIn("<option value=windows selected>", got)
        self.assertIn("name=user value='u&lt;1&gt;'", got)
        self.assertIn("placeholder='已保存（留空则不修改）'", got)

    def test_typed_values_win_and_the_saved_password_hint_goes_away(self):
        web.STATE["settings"] = Settings(mode="远端", host="srv", password="x")
        values = {
            "模式": "本机",
            "主机": "h",
            "端口": "",
            "登录方式": "sql",
            "账号": "a",
            "密码": "",
        }
        got = web.db_page(("admin", "admin"), values).decode("utf-8")
        self.assertIn("<input type=radio name=mode value=本机 checked>", got)
        self.assertNotIn("已保存（留空则不修改）", got)
        self.assertIn("name=host value='h'", got)

    def test_messages_on_the_page(self):
        got = web.db_page(
            ("admin", "admin"), msg="已保存", error="连不上"
        ).decode("utf-8")
        self.assertIn("已保存", got)
        self.assertIn("连不上", got)

    def test_saved_server_without_a_mode_decides_local_or_remote(self):
        web.STATE["settings"] = Settings(server=".\\SQLEXPRESS")
        self.assertIn(
            "value=本机 checked", web.db_page(("a", "admin")).decode("utf-8")
        )
        web.STATE["settings"] = Settings(server="10.1.1.1,1433")
        self.assertIn(
            "value=远端 checked", web.db_page(("a", "admin")).decode("utf-8")
        )


class AdminSettings(Web):
    def test_title_and_numbers_are_saved_and_cleaned(self):
        got = json.dumps(
            {
                "": {"速度 RMS": {"正常": "1", "预警": "x", "停机": "3"}},
                "M-1": {"HDm": {"正常": "5"}},
            }
        )
        ui = web.save_admin_settings(
            {"title": ["\x01我的 表头 "], "th_all": [got]}
        )
        self.assertEqual(ui["title"], "我的 表头")
        saved = json.loads((self.tmp / "ui.json").read_text("utf-8"))
        self.assertEqual(saved["title"], "我的 表头")
        self.assertEqual(
            saved["thresholds"]["速度 RMS"], {"正常": 1.0, "停机": 3.0}
        )
        self.assertEqual(
            saved["db_device_thresholds"][""]["M-1"]["HDm"], {"正常": 5.0}
        )
        self.assertEqual(ui_settings.load()["title"], "我的 表头")

    def test_a_blank_title_is_saved_blank(self):
        web.save_admin_settings({"title": [""]})
        self.assertEqual(ui_settings.load()["title"], "")
        web.save_admin_settings({})
        self.assertEqual(ui_settings.load()["title"], "")


class AdminPage(Web):
    ME = ("admin", "admin")
    USERS = {"admin": {"role": "admin"}, "o&p": {"role": "operator"}}

    def page(self, users=None, left=None, **kw):
        users = self.USERS if users is None else users
        with (
            mock.patch.object(web.auth, "load", lambda: {"users": users}),
            mock.patch.object(
                web.auth,
                "trial_left",
                lambda u: left if u.get("trial_days") else None,
            ),
        ):
            return web.admin_page(kw.pop("user", self.ME), **kw).decode("utf-8")

    def test_the_plain_page_lists_every_account_with_its_role_and_a_manage_link(
        self,
    ):
        got = self.page()
        self.assertIn(
            "<div class=ar><b>admin</b><span class=role>管理员 · 我</span>"
            "<span class=act><a href='/admin?edit=admin'>管理</a></span></div>",
            got,
        )
        self.assertIn(
            "<div class=ar><b>o&amp;p</b><span class=role>操作员</span>"
            "<span class=act><a href='/admin?edit=o%26p'>管理</a></span></div>",
            got,
        )
        self.assertIn("<div class=ar><b>admin</b>", got)
        self.assertIn(
            "<div class='ar new'><span class=act><a class=b href='/admin?edit=%2B'>添加操作员…</a></span></div>",
            got,
        )
        self.assertIn("<b>账号管理</b>", got)
        self.assertIn("<h2>账号</h2><div class=card>", got)
        self.assertIn("<title>账号管理</title>", got)
        self.assertIn(
            "管理</a></span></div><div class='ar new'><span class=act>"
            "<a class=b href='/admin?edit=%2B'>添加操作员…</a></span></div></div>",
            got,
        )
        self.assertTrue(
            got.endswith(
                "管理账号。操作员：仅可生成报告。</p></div></body></html>"
            )
        )

    def test_an_account_that_happens_to_be_called_xxxx_is_not_being_edited_by_default(
        self,
    ):
        got = self.page(dict(self.USERS, XXXX={"role": "operator"}))
        self.assertIn(
            "<div class=ar><b>XXXX</b><span class=role>操作员</span>", got
        )
        self.assertNotIn("class='ar ed'", got)

    def test_nothing_extra_is_shown_unless_asked_for(self):
        got = self.page()
        for absent in (
            "XXXX",
            "note ok",
            "note err",
            "class=badge",
            "class=ovl",
            "autofocus",
            "class=dlg",
            "class=del",
        ):
            self.assertNotIn(absent, got)

    def test_the_second_account_is_not_marked_as_me_and_the_first_is_not_an_operator(
        self,
    ):
        got = self.page(user=("o&p", "operator"))
        self.assertIn("<b>admin</b><span class=role>管理员</span>", got)
        self.assertIn("<b>o&amp;p</b><span class=role>操作员 · 我</span>", got)

    def test_a_trial_account_that_never_signed_in_shows_its_length(self):
        users = dict(self.USERS, t={"role": "operator", "trial_days": 3})
        got = self.page(users, left=datetime.timedelta(days=3))
        self.assertIn(
            "<b>t</b><span class=role>操作员 · 试用 3 天，尚未登录</span>", got
        )

    def test_a_running_trial_shows_days_and_whole_hours_left(self):
        users = dict(
            self.USERS,
            t={
                "role": "operator",
                "trial_days": 7,
                "first_login": "2026-01-01T00:00:00",
            },
        )
        got = self.page(
            users,
            left=datetime.timedelta(days=2, hours=5, minutes=59, seconds=59),
        )
        self.assertIn(
            "<b>t</b><span class=role>操作员 · 试用剩 2 天 5 小时</span>", got
        )
        got = self.page(users, left=datetime.timedelta(days=1, hours=10))
        self.assertIn(
            "<b>t</b><span class=role>操作员 · 试用剩 1 天 10 小时</span>", got
        )

    def test_a_trial_with_under_an_hour_left_is_still_running_but_at_zero_it_is_over(
        self,
    ):
        users = dict(
            self.USERS,
            t={
                "role": "operator",
                "trial_days": 7,
                "first_login": "2026-01-01T00:00:00",
            },
        )
        got = self.page(users, left=datetime.timedelta(seconds=1))
        self.assertIn(
            "<span class=role>操作员 · 试用剩 0 天 0 小时</span>", got
        )
        got = self.page(users, left=datetime.timedelta(0))
        self.assertIn("<span class=role>操作员 · 试用期已结束</span>", got)
        got = self.page(users, left=datetime.timedelta(hours=-3))
        self.assertIn("<span class=role>操作员 · 试用期已结束</span>", got)

    def test_a_permanent_account_shows_no_trial_text(self):
        self.assertNotIn("试用", self.page(left=datetime.timedelta(days=1)))

    def test_the_page_shows_the_message_the_error_and_the_verified_badge_only_when_given(
        self,
    ):
        got = self.page(msg="已保存 <1>", error="出错 <2>", sudo=True)
        self.assertIn(
            "<p class='note ok'>已保存 &lt;1&gt;</p><p class='note err'>出错 &lt;2&gt;</p>",
            got,
        )
        self.assertIn(
            "<h2>账号</h2><div class=badge>身份已验证 · 2 小时内无需重复验证</div><div class=card>",
            got,
        )

    def test_editing_another_account_offers_rename_new_password_delete_and_cancel(
        self,
    ):
        got = self.page(edit="o&p")
        self.assertIn(
            "<div class='ar ed'><form method=post action=/admin/save>"
            "<input type=hidden name=name value='o&amp;p'>"
            "<input type=text name=newname value='o&amp;p' title=账号名>"
            "<input type=password name=new placeholder='新密码（留空则不修改）' autocomplete=new-password autofocus>"
            "<a class=del href='/admin?edit=o%26p&del=1'>删除</a>"
            "<a class=b href=/admin>取消</a><button class=go>保存</button></form></div>",
            got,
        )
        self.assertIn("<div class=ar><b>admin</b>", got)

    def test_the_rename_box_keeps_what_was_typed(self):
        got = self.page(edit="o&p", values={"newname": "新<名>"})
        self.assertIn(
            "<input type=text name=newname value='新&lt;名&gt;' title=账号名>",
            got,
        )

    def test_editing_yourself_cannot_rename_or_delete(self):
        got = self.page(edit="admin")
        self.assertIn(
            "<input type=hidden name=name value='admin'><b>admin</b>"
            "<input type=password name=new",
            got,
        )
        self.assertNotIn("newname", got)
        self.assertNotIn("class=del", got)
        self.assertIn(
            "autocomplete=new-password autofocus><a class=b href=/admin>取消</a>"
            "<button class=go>保存</button></form></div>",
            got,
        )

    def test_asking_to_delete_yourself_still_shows_the_edit_form(self):
        got = self.page(edit="admin", ask=True)
        self.assertIn("action=/admin/save", got)
        self.assertNotIn("/admin/delete", got)

    def test_asking_to_delete_another_account_shows_the_confirmation(self):
        got = self.page(edit="o&p", ask=True)
        self.assertIn(
            "<div class='ar ed'><form method=post action=/admin/delete>"
            "<input type=hidden name=name value='o&amp;p'>"
            "<span class=q>确定删除“o&amp;p”？删除后该账号将无法登录。</span>"
            "<a class=b href='/admin?edit=o%26p'>取消</a><button class=del>删除</button></form></div>",
            got,
        )
        self.assertNotIn("action=/admin/save", got)

    def test_editing_one_account_leaves_the_other_rows_as_plain_rows(self):
        got = self.page(edit="o&p", ask=True)
        self.assertIn(
            "<div class=ar><b>admin</b><span class=role>管理员 · 我</span>", got
        )
        self.assertEqual(got.count("<div class='ar ed'>"), 1)

    def test_a_pending_password_check_takes_the_focus_away_from_the_fields(
        self,
    ):
        pending = ("/admin/save", {"name": "o&p"})
        got = self.page(edit="o&p", pending=pending)
        self.assertNotIn(" autofocus", got.split("class=ovl")[0])
        self.assertIn(
            "autocomplete=new-password><a class=del href='/admin?edit=o%26p&del=1'>删除</a>",
            got,
        )
        got = self.page(edit="+", pending=pending)
        self.assertNotIn(" autofocus", got.split("class=ovl")[0])
        self.assertIn(
            "placeholder=账号 value=''><input type=password name=password", got
        )

    def test_adding_an_account_shows_the_form_instead_of_the_add_link(self):
        got = self.page(edit="+")
        self.assertIn(
            "<div class='ar ed'><form method=post action=/admin/adduser>"
            "<input type=text name=name placeholder=账号 value='' autofocus>"
            "<input type=password name=password placeholder='密码（至少 6 位）' autocomplete=new-password>"
            "<select name=trial title=账号类型><option value=''>正式</option>"
            "<option value=3>试用 3 天</option><option value=7>试用 7 天</option></select>"
            "<a class=b href=/admin>取消</a><button class=go>添加</button></form></div>",
            got,
        )
        self.assertNotIn("添加操作员…", got)
        self.assertIn("<div class=ar><b>admin</b>", got)
        self.assertIn("<div class=ar><b>o&amp;p</b>", got)

    def test_the_add_form_keeps_the_name_typed_so_far(self):
        got = self.page(edit="+", values={"name": "新<人>"})
        self.assertIn(
            "name=name placeholder=账号 value='新&lt;人&gt;' autofocus>", got
        )
        self.assertIn("value=''", self.page(edit="+", values={"newname": "x"}))

    def test_the_password_dialog_names_what_is_about_to_happen(self):
        for path, what in (
            ("/admin/adduser", "要添加操作员“a&lt;b”"),
            ("/admin/delete", "要删除“a&lt;b”的账号"),
            ("/admin/save", "要改“a&lt;b”的账号"),
        ):
            got = self.page(pending=(path, {"name": "a<b", "new": "x'y"}))
            self.assertIn(
                f"<div class=ovl><form class=dlg method=post action='{path}'><b>身份验证</b>"
                f"<p>{what}，请输入您的密码。</p>"
                "<input type=hidden name='name' value='a&lt;b'><input type=hidden name='new' value='x&#x27;y'>"
                "<input type=password name=confirm_pw placeholder=你的密码 autocomplete=current-password autofocus>"
                "<div class=bt><a class=b href=/admin>取消</a><button class=go>确认</button></div></form></div>",
                got,
            )
            self.assertNotIn("class=err", got)

    def test_the_password_dialog_without_a_name_says_so_with_empty_quotes(self):
        got = self.page(pending=("/admin/adduser", {"password": "x"}))
        self.assertIn("<p>要添加操作员“”，请输入您的密码。</p>", got)

    def test_a_wrong_password_is_shown_inside_the_dialog(self):
        got = self.page(
            pending=("/admin/save", {"name": "o&p"}), dialog_error="密码<错>"
        )
        self.assertIn(
            "请输入您的密码。</p><p class=err>密码&lt;错&gt;</p><input type=hidden name='name'",
            got,
        )


class PictureList(Web):
    ME = ("admin", "admin")

    def test_each_machine_of_the_first_database_gets_a_row_with_its_picture_state(
        self,
    ):
        (self.tmp / "pics" / "M-1.png").write_bytes(png(40, 10))
        got = web.pictures_page(self.ME).decode("utf-8")
        self.assertIn(
            "<div class=row><div class=av>图</div><div class=n><b>M-1　泵一</b>"
            "<span class=muted>已有图片 ✓</span></div>",
            got,
        )
        self.assertIn(
            "<div class=n><b>M-2　泵二</b><span class=muted>还没有图片</span></div>",
            got,
        )
        self.assertNotIn("M-9", got)
        self.assertEqual(self.src.asked, ["db1"])
        self.assertIn("<input type=hidden name=machine value='M-2'>", got)
        self.assertIn("<title>测点图</title>", got)
        self.assertIn("<b>测点图</b>", got)
        self.assertIn(
            "<h2>每台设备一张测点图</h2><div class=card><div class=row>", got
        )

    def test_machine_numbers_and_names_are_escaped(self):
        self.src.machines["db1"] = [Machine("1", "A<1>", "泵&一")]
        got = web.pictures_page(self.ME).decode("utf-8")
        self.assertIn("<b>A&lt;1&gt;　泵&amp;一</b>", got)
        self.assertIn("name=machine value='A&lt;1&gt;'", got)

    def test_no_database_means_no_rows_and_no_question_to_the_source(self):
        self.src.machines = {}
        got = web.pictures_page(self.ME).decode("utf-8")
        self.assertIn("<div class=card></div>", got)
        self.assertEqual(self.src.asked, [])

    def test_the_message_and_the_error_show_only_when_given(self):
        plain = web.pictures_page(self.ME).decode("utf-8")
        self.assertNotIn("XXXX", plain)
        self.assertNotIn("class='note ok'", plain)
        self.assertNotIn("class='note err'", plain)
        got = web.pictures_page(self.ME, msg="好 <1>", error="坏 <2>").decode(
            "utf-8"
        )
        self.assertIn(
            "<p class='note ok'>好 &lt;1&gt;</p><p class='note err'>坏 &lt;2&gt;</p>",
            got,
        )


class LoginShells(Web):
    def test_the_reset_and_first_setup_pages_use_the_login_look(self):
        with mock.patch.object(web, "_machine", lambda: "AAAA"):
            self.assertIn(
                "<body class='login'>", web.forgot_page().decode("utf-8")
            )
            self.assertNotIn("XXXX", web.forgot_page().decode("utf-8"))
        self.assertIn("<body class='login'>", web.setup_page().decode("utf-8"))
        self.assertNotIn("XXXX", web.setup_page().decode("utf-8"))

    def test_the_connection_page_titles_itself_and_shows_nothing_extra_by_default(
        self,
    ):
        got = web.db_page(("admin", "admin")).decode("utf-8")
        self.assertIn("<title>数据库连接</title>", got)
        self.assertIn("<b>数据库连接</b>", got)
        for absent in ("XXXX", "note ok", "note err", "能看到的库"):
            self.assertNotIn(absent, got)
        self.assertIn("placeholder=''", got)

    def test_a_remote_windows_login_marks_the_other_choices_as_not_chosen(self):
        web.STATE["settings"] = Settings(
            mode="远端", host="srv", port="1444", auth="windows"
        )
        got = web.db_page(("admin", "admin")).decode("utf-8")
        self.assertIn("<input type=radio name=mode value=本机>", got)
        self.assertIn("<option value=sql>SQL 身份验证</option>", got)
        self.assertIn("<option value=windows selected>", got)

    def test_nothing_saved_and_no_server_means_this_machine_and_a_dotted_server_too(
        self,
    ):
        for server in ("", ".\\SQLEXPRESS"):
            web.STATE["settings"] = Settings(server=server)
            got = web.db_page(("admin", "admin")).decode("utf-8")
            self.assertIn("value=本机 checked", got)
        web.STATE["settings"] = Settings(server="srv1")
        self.assertIn(
            "value=远端 checked",
            web.db_page(("admin", "admin")).decode("utf-8"),
        )

    def test_the_saved_login_is_shown_only_when_a_mode_was_saved(self):
        web.STATE["settings"] = Settings(auth="windows")
        self.assertIn(
            "<option value=sql selected>",
            web.db_page(("admin", "admin")).decode("utf-8"),
        )
        web.STATE["settings"] = Settings(mode="本机", auth="windows")
        self.assertIn(
            "<option value=windows selected>",
            web.db_page(("admin", "admin")).decode("utf-8"),
        )

    def test_typed_values_come_back_and_the_saved_password_hint_goes_away(self):
        web.STATE["settings"] = Settings(password="x")
        values = {
            "模式": "远端",
            "主机": "h<1>",
            "端口": "",
            "登录方式": "sql",
            "账号": "u",
            "密码": "",
        }
        got = web.db_page(("admin", "admin"), values).decode("utf-8")
        self.assertIn("name=host value='h&lt;1&gt;'", got)
        self.assertIn("name=port value='1433'", got)
        self.assertIn("placeholder=''", got)
        self.assertNotIn("已保存", got)

    def test_messages_show_only_when_given(self):
        got = web.db_page(("admin", "admin"), msg="好", error="").decode(
            "utf-8"
        )
        self.assertIn("<p class='note ok'>好</p>", got)
        self.assertNotIn("note err", got)
        got = web.db_page(("admin", "admin"), error="坏").decode("utf-8")
        self.assertIn("<p class='note err'>坏</p>", got)
        self.assertNotIn("note ok", got)


class SmallHelpers(Web):
    def test_page_notes_are_exactly_what_was_given(self):
        self.assertEqual(web._notes("", ""), "")
        self.assertEqual(
            web._notes("好 <1>", ""), "<p class='note ok'>好 &lt;1&gt;</p>"
        )
        self.assertEqual(
            web._notes("", "坏 <2>"), "<p class='note err'>坏 &lt;2&gt;</p>"
        )

    def test_the_top_bar_names_the_account_not_its_role(self):
        self.assertEqual(
            web._topbar(("小李", "operator"), "标题"),
            "<div class=top><a href=/>‹ 返回出报告</a><b>标题</b>"
            "<span>小李 · <a href=/logout>退出</a></span></div>",
        )

    def test_a_machine_number_with_the_letter_x_is_a_real_machine(self):
        self.src.machines["db1"] = [Machine("1", "AX-1", "泵")]
        self.assertTrue(web._has_machine(self.src, "AX-1", "db1"))
        for bad in (
            "a/b",
            "a\\b",
            "a:b",
            "a*b",
            "a?b",
            'a"b',
            "a<b",
            "a>b",
            "a|b",
            "a..b",
            "",
        ):
            self.assertFalse(web._has_machine(self.src, bad, "db1"), bad)

    def test_the_chosen_database_is_asked_first_and_alone_when_it_has_the_machine(
        self,
    ):
        self.assertTrue(web._has_machine(self.src, "M-9", "db2"))
        self.assertEqual(self.src.asked, ["db2"])

    def test_technique_names_are_not_asked_for_without_a_database(self):
        asked = []

        class S:
            def techniques(self, db):
                asked.append(db)
                return {"a": "b"}

        self.assertEqual(web.technique_names(S(), ""), {})
        self.assertEqual(asked, [])
        self.assertEqual(web.technique_names(S(), "db1"), {"a": "b"})

    def test_the_page_estimate_uses_the_report_settings_and_the_chosen_limits(
        self,
    ):
        seen = []
        with mock.patch.object(
            web,
            "estimate_report_pages",
            lambda *a: seen.append(a) or [("M-1", 1)],
        ):
            web.estimate_text(F())
        devices, cfg, items, decimals, thresholds, every = seen[0]
        self.assertEqual(cfg.picture_dir, self.tmp / "pics")
        self.assertEqual(items, ["速度 RMS"])
        self.assertEqual(thresholds("M-1")["速度 RMS"]["停机"], 7.2)

    def test_no_licence_stops_the_program_with_code_2_and_keeps_the_reason(
        self,
    ):
        e = web.NoLicense("没有授权")
        self.assertEqual((e.code, e.why), (2, "没有授权"))

    def test_the_running_check_does_not_wait_long_for_a_silent_program(self):
        (self.tmp / web.PORT_FILE).write_text("5555", "utf-8")
        seen = []

        def fake(url, timeout=None):
            seen.append((url, timeout))
            raise OSError("silent")

        with mock.patch.object(web.urllib.request, "urlopen", fake):
            self.assertIsNone(web.running_url(self.tmp))
        self.assertEqual(seen[0][0], "http://127.0.0.1:5555/ping")
        self.assertTrue(0 < seen[0][1] <= 2)

    def test_the_second_console_is_still_checked_when_the_first_is_missing(
        self,
    ):
        class Bad:
            encoding = "ascii"
            got = None

            def reconfigure(self, **kw):
                self.got = kw

        bad = Bad()
        with (
            mock.patch.object(web.sys, "stdout", None),
            mock.patch.object(web.sys, "stderr", bad),
        ):
            web._safe_console()
        self.assertEqual(bad.got["encoding"], "utf-8")


class Threads(unittest.TestCase):
    def spy(self):
        made = []
        real = threading.Thread

        class Spy(real):
            def __init__(self, *a, **kw):
                super().__init__(*a, **kw)
                made.append(self)

        return Spy, made

    def test_opening_a_file_on_windows_never_keeps_the_program_alive(self):
        Spy, made = self.spy()
        with (
            mock.patch.object(web.sys, "platform", "win32"),
            mock.patch.object(web, "_startfile", lambda p: None),
            mock.patch.object(web.threading, "Thread", Spy),
        ):
            web.open_file("a.docx")
        made[0].join()
        self.assertTrue(made[0].daemon)

    def test_printing_on_windows_never_keeps_the_program_alive(self):
        Spy, made = self.spy()
        with (
            mock.patch.object(web.sys, "platform", "win32"),
            mock.patch.object(
                web.os, "startfile", lambda p, v: None, create=True
            ),
            mock.patch.object(web.threading, "Thread", Spy),
        ):
            web.print_file("a.docx")
        self.assertTrue(made[0].daemon)


class Handlers(Web):
    """Handler 的几个小方法，不开网络。"""

    def handler(self, headers=None):
        h = object.__new__(web.Handler)
        h.sent = []
        h.send_response = lambda code, *a: h.sent.append(("status", code))
        h.send_header = lambda k, v: h.sent.append((k, v))
        h.end_headers = lambda: h.sent.append("end")
        h.wfile = io.BytesIO()
        h.headers = email.message.Message()
        for k, v in (headers or {}).items():
            h.headers[k] = v
        h.command = "GET"
        h.path = "/"
        return h

    def test_json_replies_are_utf8_with_chinese_kept_readable(self):
        h = self.handler()
        h._json({"text": "没连上"})
        self.assertEqual(
            h.wfile.getvalue(), '{"text": "没连上"}'.encode("utf-8")
        )
        self.assertEqual(
            h.sent,
            [
                ("status", 200),
                ("Content-Type", "application/json; charset=utf-8"),
                "end",
            ],
        )

    def test_the_inline_picture_reply_is_a_short_json_with_the_result(self):
        h = self.handler({"X-Inline": "1"})
        out = []
        h._send = lambda body, *a, **kw: out.append(body)
        h._pic_reply(("a", "admin"))
        self.assertEqual(
            json.loads(out[0]), {"ok": True, "text": "", "show": False}
        )
        h._pic_reply(("a", "admin"), msg="已上传 <1>", show=True)
        self.assertEqual(
            json.loads(out[1]), {"ok": True, "text": "已上传 <1>", "show": True}
        )
        h._pic_reply(("a", "admin"), msg="好", error="太大了")
        self.assertEqual(
            json.loads(out[2]), {"ok": False, "text": "太大了", "show": False}
        )

    def test_without_the_inline_mark_the_whole_picture_page_comes_back(self):
        h = self.handler()
        out = []
        h._send = lambda body, *a, **kw: out.append(body)
        h._pic_reply(("a", "admin"), msg="已上传")
        self.assertIn("<h2>每台设备一张测点图</h2>", out[0].decode("utf-8"))
        self.assertIn("已上传", out[0].decode("utf-8"))

    def test_the_verified_state_ends_exactly_at_its_time(self):
        h = self.handler()
        h._tok = lambda: "tok"
        t = datetime.datetime(2026, 11, 1, 12, 0, 0)

        class Clock:
            min = datetime.datetime.min

            @staticmethod
            def now():
                return t

        fake = type("M", (), {"datetime": Clock})
        self.addCleanup(web.SUDO.clear)
        with mock.patch.object(web, "datetime", fake):
            web.SUDO["tok"] = t
            self.assertFalse(h._sudo())
            web.SUDO["tok"] = t + datetime.timedelta(seconds=1)
            self.assertTrue(h._sudo())
            web.SUDO["tok"] = t - datetime.timedelta(seconds=1)
            self.assertFalse(h._sudo())
            del web.SUDO["tok"]
            self.assertFalse(h._sudo())


class Routes(Web):
    """真的开一个本地服务，直接请求几个页面（账号用假的）。"""

    def setUp(self):
        super().setUp()
        self.user = ("admin", "admin")
        outer = self
        for p in (
            mock.patch.object(web.Handler, "_user", lambda self: outer.user),
            mock.patch.object(web.auth, "needs_setup", lambda: False),
        ):
            p.start()
            self.addCleanup(p.stop)
        self.httpd = http.server.ThreadingHTTPServer(
            ("127.0.0.1", 0), web.Handler
        )
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()
        self.addCleanup(self.httpd.server_close)
        self.addCleanup(self.httpd.shutdown)
        self.addCleanup(web.SUDO.clear)

    def get(self, path, cookie=""):
        c = http.client.HTTPConnection(
            "127.0.0.1", self.httpd.server_address[1]
        )
        c.request("GET", path, headers={"Cookie": cookie} if cookie else {})
        r = c.getresponse()
        return r.status, dict(r.getheaders()), r.read()

    def test_leaving_ends_the_verified_state_of_that_login(self):
        web.SUDO["abc"] = datetime.datetime.now() + datetime.timedelta(hours=1)
        web.SUDO["other"] = datetime.datetime.now() + datetime.timedelta(
            hours=1
        )
        status, headers, body = self.get("/logout", "s=abc")
        self.assertEqual(status, 200)
        self.assertNotIn("abc", web.SUDO)
        self.assertIn("other", web.SUDO)
        self.assertEqual(headers["Set-Cookie"], "s=; Max-Age=0; Path=/")

    def test_a_made_report_downloads_with_its_name_and_type(self):
        for name, kind in (
            (
                "报告 1.docx",
                "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            ),
            ("报告.PDF", "application/pdf"),
        ):
            f = self.tmp / name
            f.write_bytes(b"FILE-" + name.encode("utf-8"))
            web.STATE["made"] = {name: f}
            status, headers, body = self.get(
                "/download?f=" + web.urllib.parse.quote(name)
            )
            self.assertEqual(status, 200)
            self.assertEqual(headers["Content-Type"], kind)
            self.assertEqual(
                headers["Content-Disposition"],
                "attachment; filename*=UTF-8''" + web.urllib.parse.quote(name),
            )
            self.assertEqual(body, b"FILE-" + name.encode("utf-8"))

    def test_a_file_that_was_not_made_is_not_found(self):
        status, headers, body = self.get("/download?f=x.docx")
        self.assertEqual(status, 404)
        self.assertIn("找不到文件", body.decode("utf-8"))
        self.assertEqual(self.get("/download")[0], 404)

    def test_two_reports_with_one_file_name_each_keep_their_own_link(self):
        def fake(devices, cfg, out, **kw):
            Path(out).write_bytes(b"IN-" + Path(out).parent.name.encode())

        links = []
        with mock.patch.object(web, "build_report", fake):
            for folder in ("a", "b"):
                (self.tmp / folder).mkdir()
                c = http.client.HTTPConnection(
                    "127.0.0.1", self.httpd.server_address[1]
                )
                c.request(
                    "POST",
                    "/generate",
                    web.urllib.parse.urlencode(
                        {
                            "db": "db1",
                            "machine": "M-1",
                            "item": "速度 RMS",
                            "fname": "日报",
                            "outdir": str(self.tmp / folder),
                        }
                    ),
                    {"Content-Type": "application/x-www-form-urlencoded"},
                )
                page = c.getresponse().read().decode("utf-8")
                links.append(page.split("<a download href='")[1].split("'")[0])
        for link, folder in zip(links, ("a", "b")):
            status, headers, body = self.get(link)
            self.assertEqual(
                (status, body), (200, b"IN-" + folder.encode()), link
            )
            self.assertIn(
                web.urllib.parse.quote("日报.docx"),
                headers["Content-Disposition"],
            )
        self.assertEqual(
            self.get("/download?f=" + web.urllib.parse.quote("日报_9.docx"))[0],
            404,
        )

    def test_a_picture_is_sent_with_the_type_of_its_file(self):
        for ext, kind in (
            (".png", "image/png"),
            (".jpg", "image/jpeg"),
            (".jpeg", "image/jpeg"),
            (".bmp", "image/bmp"),
            (".gif", "image/gif"),
        ):
            for old in (self.tmp / "pics").glob("M-1.*"):
                old.unlink()
            (self.tmp / "pics" / ("M-1" + ext)).write_bytes(
                b"PIC" + ext.encode()
            )
            status, headers, body = self.get("/picture?m=M-1&db=db1")
            self.assertEqual(
                (
                    status,
                    headers["Content-Type"],
                    headers["Cache-Control"],
                    body,
                ),
                (200, kind, "no-store", b"PIC" + ext.encode()),
            )

    def test_a_picture_is_looked_for_in_the_database_named_in_the_address_first(
        self,
    ):
        (self.tmp / "pics" / "M-9.png").write_bytes(b"x")
        self.assertEqual(self.get("/picture?m=M-9&db=db2")[0], 200)
        self.assertEqual(self.src.asked, ["db2"])

    def test_a_missing_picture_or_machine_is_not_found(self):
        self.assertEqual(self.get("/picture?m=M-1&db=db1")[0], 404)
        self.assertIn(
            "没有这张图", self.get("/picture?m=NOPE")[2].decode("utf-8")
        )

    def test_only_the_administrator_may_open_the_admin_pages(self):
        self.user = ("op", "operator")
        for path, text in (
            ("/pictures", "仅管理员可更换测点图。<a href=/>返回</a>"),
            ("/db", "仅管理员可修改数据库连接。<a href=/>返回</a>"),
            ("/admin", "仅管理员可管理账号。<a href=/>返回</a>"),
        ):
            status, headers, body = self.get(path)
            self.assertEqual(status, 403, path)
            self.assertIn(text, body.decode("utf-8"))

    def test_the_demo_report_is_made_and_the_browser_is_sent_to_its_download(
        self,
    ):
        import spm_report.demo as demo

        def fake(out, now):
            Path(out).write_bytes(b"d")

        web.STATE["settings"].output_dir.mkdir(parents=True, exist_ok=True)
        with mock.patch.object(demo, "build_demo", fake):
            c = http.client.HTTPConnection(
                "127.0.0.1", self.httpd.server_address[1]
            )
            c.request("GET", "/demo")
            r = c.getresponse()
            r.read()
        self.assertEqual(r.status, 302)
        loc = r.getheader("Location")
        self.assertRegex(
            web.urllib.parse.unquote(loc),
            r"^/download\?f=演示报告_测试文字行_\d{8}-\d{6}\.docx$",
        )


class Startup(unittest.TestCase):
    real_serve = staticmethod(web.serve)

    def setUp(self):
        self.calls = []
        self.httpd = mock.Mock()
        self.opened = []
        for p in (
            mock.patch.object(web, "_safe_console", lambda: None),
            mock.patch.object(web, "running_url", lambda: None),
            mock.patch.object(web, "serve", self.fake_serve),
            mock.patch.object(
                web.webbrowser, "open", lambda url: self.opened.append(url)
            ),
        ):
            p.start()
            self.addCleanup(p.stop)

    def fake_serve(self, *a):
        self.calls.append(a)
        return self.httpd

    def test_the_defaults_are_the_standard_port_and_a_browser(self):
        web.main([])
        self.assertEqual(self.calls, [("", 8765, True)])
        self.httpd.serve_forever.assert_called_once_with()

    def test_the_command_line_choices_are_passed_on(self):
        web.main(["--source", "mock", "--port", "9000", "--no-browser"])
        self.assertEqual(self.calls, [("mock", 9000, False)])

    def test_pressing_ctrl_c_ends_quietly(self):
        self.httpd.serve_forever.side_effect = KeyboardInterrupt
        web.main([])

    def test_an_already_running_program_is_opened_instead_of_starting_another(
        self,
    ):
        out = io.StringIO()
        with (
            mock.patch.object(
                web, "running_url", lambda: "http://127.0.0.1:1234/"
            ),
            contextlib.redirect_stdout(out),
        ):
            web.main([])
            web.main(["--no-browser"])
        self.assertEqual(
            out.getvalue(), "已经在运行，打开：http://127.0.0.1:1234/\n" * 2
        )
        self.assertEqual(self.opened, ["http://127.0.0.1:1234/"])
        self.assertEqual(self.calls, [])

    def test_the_already_running_notice_is_flushed_at_once_so_the_launcher_window_shows_it(
        self,
    ):
        prints = []
        with (
            mock.patch.object(
                web, "running_url", lambda: "http://127.0.0.1:1234/"
            ),
            mock.patch.object(
                web, "print", lambda *a, **k: prints.append((a, k)), create=True
            ),
        ):
            web.main(["--no-browser"])
        self.assertEqual(
            prints,
            [(("已经在运行，打开：http://127.0.0.1:1234/",), {"flush": True})],
        )

    def test_a_missing_licence_shows_the_reason_and_starts_again_once_it_is_fixed(
        self,
    ):
        from spm_report import license as lic

        asked = []
        first = []

        def serve(*a):
            self.calls.append(a)
            if not first:
                first.append(1)
                raise web.NoLicense("没有授权")
            return self.httpd

        with (
            mock.patch.object(web, "serve", serve),
            mock.patch.object(
                lic, "notify", lambda why: asked.append(why) or True
            ),
        ):
            web.main(["--source", "mock", "--port", "9001"])
        self.assertEqual(asked, ["没有授权"])
        self.assertEqual(self.calls, [("mock", 9001, True)] * 2)

    def test_a_missing_licence_that_is_not_fixed_ends_the_program(self):
        from spm_report import license as lic

        def serve(*a):
            raise web.NoLicense("没有授权")

        with (
            mock.patch.object(web, "serve", serve),
            mock.patch.object(lic, "notify", lambda why: False),
        ):
            with self.assertRaises(web.NoLicense):
                web.main([])

    def test_serve_uses_the_standard_port_when_none_is_given(self):
        from spm_report import license as lic

        seen = []

        class FakeServer:
            def __init__(self, addr, handler):
                seen.append(addr)
                self.server_address = addr

        tmp = Path(tempfile.mkdtemp())
        settings = Settings(output_dir=tmp / "out")
        with (
            mock.patch.object(lic, "check", lambda: (True, "ok")),
            mock.patch.object(web, "load_settings", lambda: settings),
            mock.patch.object(web, "make_source", lambda s, k: object()),
            mock.patch.object(web.auth, "needs_setup", lambda: False),
            mock.patch.object(web, "ThreadingHTTPServer", FakeServer),
            mock.patch.object(web, "ROOT", tmp),
            mock.patch.object(web, "launcher_dirs", lambda: []),
        ):
            self.real_serve(open_browser=False)
        self.assertEqual(seen, [("127.0.0.1", 8765)])
        self.assertEqual((tmp / web.PORT_FILE).read_text("utf-8"), "8765")

    def test_serve_keeps_the_settings_and_source_and_opens_the_browser_half_a_second_later(
        self,
    ):
        from spm_report import license as lic

        timers = []

        class FakeServer:
            def __init__(self, addr, handler):
                self.server_address = addr

        class FakeTimer:
            def __init__(self, delay, fn):
                timers.append((delay, fn))

            def start(self):
                timers.append("started")

        tmp = Path(tempfile.mkdtemp())
        settings = Settings(output_dir=tmp / "out")
        source = object()
        with (
            mock.patch.object(lic, "check", lambda: (True, "ok")),
            mock.patch.object(web, "load_settings", lambda: settings),
            mock.patch.object(web, "make_source", lambda s, k: source),
            mock.patch.object(web.auth, "needs_setup", lambda: False),
            mock.patch.object(web, "ThreadingHTTPServer", FakeServer),
            mock.patch.object(web, "ROOT", tmp),
            mock.patch.object(web, "launcher_dirs", lambda: []),
            mock.patch.object(web.threading, "Timer", FakeTimer),
        ):
            self.real_serve("", 9123, True)
            self.assertIs(web.STATE["settings"], settings)
            self.assertIs(web.STATE["source"], source)
        self.assertTrue((tmp / "out").is_dir())
        self.assertEqual(timers[1], "started")
        self.assertEqual(timers[0][0], 0.5)
        timers[0][1]()
        self.assertEqual(self.opened, ["http://127.0.0.1:9123/"])


class Trial(unittest.TestCase):
    def test_a_trial_account_is_one_with_time_left(self):
        with (
            mock.patch.object(
                web.auth, "load", lambda: {"users": {"t": {"x": 1}}}
            ),
            mock.patch.object(
                web.auth,
                "trial_left",
                lambda u: (
                    datetime.timedelta(hours=1) if u == {"x": 1} else None
                ),
            ),
        ):
            self.assertTrue(web._is_trial(("t", "operator")))
            self.assertFalse(web._is_trial(("other", "operator")))
        with (
            mock.patch.object(web.auth, "load", lambda: {"users": {"t": {}}}),
            mock.patch.object(web.auth, "trial_left", lambda u: None),
        ):
            self.assertFalse(web._is_trial(("t", "admin")))

    def test_no_user_is_not_a_trial(self):
        self.assertFalse(web._is_trial(None))
        self.assertFalse(web._is_trial(()))


class MakeReport(Web):
    USER = ("admin", "admin")

    def setUp(self):
        super().setUp()
        self.calls = []

        def fake(devices, cfg, out, **kw):
            self.calls.append((devices, out, kw))
            Path(out).write_bytes(b"x")

        p = mock.patch.object(web, "build_report", fake)
        p.start()
        self.addCleanup(p.stop)
        t = mock.patch.object(web, "_is_trial", lambda user: user[0] == "trial")
        t.start()
        self.addCleanup(t.stop)

    def test_a_problem_in_the_selection_is_passed_on(self):
        self.assertEqual(
            web.make_report(self.USER, F(db="")), (None, "请先选择数据库")
        )
        self.assertEqual(self.calls, [])

    def test_the_default_folder_and_a_dated_name(self):
        (self.tmp / "out").mkdir()
        got, problem = web.make_report(self.USER, F())
        self.assertEqual(problem, "")
        path, n, pages, decimals = got
        self.assertEqual(path.parent, self.tmp / "out")
        self.assertRegex(path.name, r"^报告_\d{8}-\d{6}\.docx$")
        self.assertEqual((n, pages, decimals), (1, 1, 2))
        self.assertTrue(path.exists())
        self.assertEqual(web.STATE["made"][path.name], path)

    def test_the_chosen_folder_and_file_name(self):
        got, _ = web.make_report(
            self.USER, F(outdir=str(self.tmp), fname="我的报告")
        )
        self.assertEqual(got[0], self.tmp / "我的报告.docx")
        again, _ = web.make_report(
            self.USER, F(outdir=str(self.tmp), fname="我的报告")
        )
        self.assertEqual(again[0], self.tmp / "我的报告_2.docx")
        self.assertTrue(got[0].exists())

    def test_a_folder_that_does_not_exist_is_an_error(self):
        got, problem = web.make_report(
            self.USER, F(outdir=str(self.tmp / "没有"))
        )
        self.assertIsNone(got)
        self.assertEqual(
            problem, f"保存位置「{self.tmp / '没有'}」不存在，请重新选择文件夹"
        )
        self.assertEqual(self.calls, [])

    def test_the_pdf_choice_makes_a_pdf_with_the_pdf_builder(self):
        import spm_report.render_pdf as rp

        seen = []

        def fake_pdf(devices, cfg, out, **kw):
            seen.append(out)
            Path(out).write_bytes(b"x")

        with mock.patch.object(rp, "build_pdf", fake_pdf):
            got, _ = web.make_report(
                self.USER, F(outdir=str(self.tmp), fname="a", fmt="pdf")
            )
        self.assertEqual(got[0], self.tmp / "a.pdf")
        self.assertEqual(seen, [self.tmp / "a.pdf"])
        self.assertEqual(self.calls, [])

    def test_what_the_builder_is_told(self):
        web.make_report(
            self.USER,
            F(
                outdir=str(self.tmp),
                fname="a",
                decimals="0",
                date_from="2026/11/01",
            ),
        )
        devices, out, kw = self.calls[0]
        self.assertEqual([m.no for m, _ in devices], ["M-1"])
        self.assertEqual(kw["items"], ["速度 RMS"])
        self.assertEqual(
            (kw["decimals"], kw["every"], kw["trial"]), (0, True, False)
        )
        self.assertIsInstance(kw["now"], D)
        self.assertEqual(kw["title"], ui_settings.load()["title"])
        self.assertEqual(kw["thresholds"]("M-1")["速度 RMS"]["停机"], 7.2)

    def test_a_trial_account_gets_the_trial_mark(self):
        web.make_report(
            ("trial", "operator"), F(outdir=str(self.tmp), fname="a")
        )
        self.assertTrue(self.calls[0][2]["trial"])

    def test_demo_data_is_marked_in_the_title(self):
        self.src.is_mock = True
        web.make_report(
            self.USER, F(outdir=str(self.tmp), fname="a", title="表头")
        )
        self.assertEqual(self.calls[0][2]["title"], "【演示数据】表头")

    def test_a_title_in_the_form_is_saved_for_next_time(self):
        web.make_report(
            self.USER, F(outdir=str(self.tmp), fname="a", title="新表头")
        )
        self.assertEqual(ui_settings.load()["title"], "新表头")
        web.make_report(self.USER, F(outdir=str(self.tmp), fname="b"))
        self.assertEqual(self.calls[1][2]["title"], "新表头")

    def test_an_open_file_or_a_locked_folder_gives_a_clear_message(self):
        def deny(*a, **k):
            raise PermissionError("x")

        with mock.patch.object(web, "build_report", deny):
            got, problem = web.make_report(
                self.USER, F(outdir=str(self.tmp), fname="a")
            )
        self.assertIsNone(got)
        self.assertEqual(
            problem,
            f"无法保存到「{self.tmp}」：同名文件已打开，或文件夹无写入权限",
        )
        self.assertNotIn("made", web.STATE)

    def test_pages_are_estimated_for_every_device(self):
        got, _ = web.make_report(
            self.USER,
            F(machine=("M-1", "M-2"), outdir=str(self.tmp), fname="a"),
        )
        self.assertEqual((got[1], got[2]), (2, 2))

    def test_made_file_only_finds_reports_this_program_made(self):
        (self.tmp / "out").mkdir()
        got, _ = web.make_report(self.USER, F(outdir=str(self.tmp), fname="a"))
        self.assertEqual(web.made_file("a.docx"), got[0])
        self.assertIsNone(web.made_file("b.docx"))
        self.assertIsNone(web.made_file(""))
        self.assertIsNone(web.made_file("../a.docx"))
        self.assertIsNone(web.made_file(str(self.tmp / "a.docx")))

    def test_made_file_also_looks_in_the_default_folder(self):
        out = self.tmp / "out"
        out.mkdir()
        (out / "x.pdf").write_bytes(b"1")
        (out / "X.DOCX").write_bytes(b"1")
        (out / "x.txt").write_bytes(b"1")
        (out / "dir.docx").mkdir()
        self.assertEqual(web.made_file("x.pdf"), out / "x.pdf")
        self.assertEqual(web.made_file("X.DOCX"), out / "X.DOCX")
        self.assertIsNone(web.made_file("x.txt"))
        self.assertIsNone(web.made_file("dir.docx"))
        self.assertIsNone(web.made_file("none.docx"))


class Printing(unittest.TestCase):
    def test_pdf_goes_to_the_pdf_printer_module(self):
        import spm_report.pdf_print as pp

        seen = []
        with mock.patch.object(
            pp,
            "print_pdf",
            lambda path, printer: seen.append((path, printer)) or (True, ""),
        ):
            self.assertEqual(web.print_file("a.PDF", "HP"), (True, ""))
        self.assertEqual(seen, [("a.PDF", "HP")])

    def test_only_windows_can_print_word_files(self):
        with mock.patch.object(web.sys, "platform", "darwin"):
            self.assertEqual(
                web.print_file("a.docx"), (False, "请在 Windows 上打印")
            )
            self.assertEqual(
                web.print_file("a.docx", "HP"), (False, "请在 Windows 上打印")
            )

    def test_a_chosen_printer_is_used(self):
        seen = []
        with (
            mock.patch.object(web.sys, "platform", "win32"),
            mock.patch.object(
                web.output,
                "print_to",
                lambda path, printer: (
                    seen.append((path, printer)) or (True, "")
                ),
            ),
        ):
            self.assertEqual(web.print_file("a.docx", "HP"), (True, ""))
        self.assertEqual(seen, [("a.docx", "HP")])

    def test_the_default_printer_uses_the_shell_print_action(self):
        calls = []
        with (
            mock.patch.object(web.sys, "platform", "win32"),
            mock.patch.object(
                web.os,
                "startfile",
                lambda p, verb: calls.append((p, verb)),
                create=True,
            ),
        ):
            self.assertEqual(web.print_file("a.docx"), (True, ""))
        self.assertEqual(calls, [("a.docx", "print")])

    def test_no_word_or_printer_gives_a_clear_message(self):
        def boom(p, verb):
            raise OSError("no app")

        with (
            mock.patch.object(web.sys, "platform", "win32"),
            mock.patch.object(web.os, "startfile", boom, create=True),
        ):
            self.assertEqual(
                web.print_file("a.docx"),
                (False, "无法打印：未安装 Word 或 WPS，或未设置默认打印机"),
            )

    def test_a_stuck_print_dialog_does_not_hang_the_page(self):
        release = threading.Event()
        real_join = threading.Thread.join

        def stuck(p, verb):
            release.wait(5)

        with (
            mock.patch.object(web.sys, "platform", "win32"),
            mock.patch.object(web.os, "startfile", stuck, create=True),
            mock.patch.object(
                threading.Thread,
                "join",
                lambda self, timeout=None: real_join(self, 0.2),
            ),
        ):
            got = web.print_file("a.docx")
        release.set()
        self.assertEqual(
            got, (False, "打印状态未确认，请先检查 Word 或打印窗口，勿重复点击")
        )


class Opening(unittest.TestCase):
    def test_mac_opens_with_the_open_command(self):
        with (
            mock.patch.object(web.sys, "platform", "darwin"),
            mock.patch.object(web.subprocess, "Popen") as popen,
        ):
            web.open_file("/x/a.docx")
        popen.assert_called_once_with(["open", "/x/a.docx"])

    def test_other_systems_do_nothing_and_a_failure_is_silent(self):
        with (
            mock.patch.object(web.sys, "platform", "linux"),
            mock.patch.object(web.subprocess, "Popen") as popen,
        ):
            web.open_file("/x/a.docx")
        popen.assert_not_called()
        with (
            mock.patch.object(web.sys, "platform", "darwin"),
            mock.patch.object(
                web.subprocess, "Popen", side_effect=OSError("x")
            ),
        ):
            self.assertIsNone(web.open_file("/x/a.docx"))

    def test_windows_opens_in_the_background(self):
        done = threading.Event()
        seen = []
        with (
            mock.patch.object(web.sys, "platform", "win32"),
            mock.patch.object(
                web, "_startfile", lambda p: (seen.append(p), done.set())
            ),
        ):
            self.assertIsNone(web.open_file("C:/a.docx"))
            self.assertTrue(done.wait(3))
        self.assertEqual(seen, ["C:/a.docx"])

    def test_startfile_swallows_errors(self):
        calls = []
        with mock.patch.object(
            web.os, "startfile", lambda p: calls.append(p), create=True
        ):
            web._startfile("p")
        self.assertEqual(calls, ["p"])

        def boom(p):
            raise OSError("x")

        with mock.patch.object(web.os, "startfile", boom, create=True):
            self.assertIsNone(web._startfile("p"))


class Running(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())

    def serve(self, body):
        class H(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                self.send_response(200)
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *a):
                pass

        httpd = http.server.HTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        self.addCleanup(httpd.server_close)
        self.addCleanup(httpd.shutdown)
        return httpd.server_address[1]

    def test_names(self):
        self.assertEqual(
            (web.LAUNCHER_NAME, web.PING, web.PORT_FILE),
            ("打开报告.url", b"SPMReport-running", "运行端口.txt"),
        )

    def test_nothing_running(self):
        self.assertIsNone(web.running_url(self.tmp))

    def test_a_port_nobody_listens_on_is_not_running(self):
        (self.tmp / web.PORT_FILE).write_text("1", "utf-8")
        self.assertIsNone(web.running_url(self.tmp))
        (self.tmp / web.PORT_FILE).write_text("abc", "utf-8")
        self.assertIsNone(web.running_url(self.tmp))

    def test_our_own_program_answering_ping_is_running(self):
        port = self.serve(web.PING)
        (self.tmp / web.PORT_FILE).write_text(f" {port}\n", "utf-8")
        self.assertEqual(web.running_url(self.tmp), f"http://127.0.0.1:{port}/")

    def test_another_program_on_that_port_is_not_ours(self):
        port = self.serve(b"something else")
        (self.tmp / web.PORT_FILE).write_text(str(port), "utf-8")
        self.assertIsNone(web.running_url(self.tmp))

    def test_launcher_dirs(self):
        with mock.patch.dict(
            web.os.environ, {"SPM_LAUNCHER_DIR": str(self.tmp)}
        ):
            self.assertEqual(web.launcher_dirs(), [self.tmp])
        env = {
            k: v for k, v in web.os.environ.items() if k != "SPM_LAUNCHER_DIR"
        }
        with mock.patch.dict(web.os.environ, env, clear=True):
            self.assertEqual(web.launcher_dirs(), [])

    def test_write_launcher_makes_an_internet_shortcut_in_every_folder(self):
        a, b = self.tmp / "a", self.tmp / "b"
        a.mkdir()
        b.mkdir()
        got = web.write_launcher("http://127.0.0.1:8765/", [a, b])
        self.assertEqual(got, [a / "打开报告.url", b / "打开报告.url"])
        self.assertEqual(
            (a / "打开报告.url").read_text("utf-8"),
            "[InternetShortcut]\nURL=http://127.0.0.1:8765/\n",
        )

    def test_a_folder_that_cannot_be_written_is_skipped_quietly(self):
        a = self.tmp / "a"
        a.mkdir()
        got = web.write_launcher("http://x/", [self.tmp / "没有", a])
        self.assertEqual(got, [a / "打开报告.url"])
        self.assertEqual(web.write_launcher("http://x/", []), [])

    def test_without_folders_it_uses_the_launcher_folders(self):
        with mock.patch.dict(
            web.os.environ, {"SPM_LAUNCHER_DIR": str(self.tmp)}
        ):
            self.assertEqual(
                web.write_launcher("http://x/"), [self.tmp / "打开报告.url"]
            )


class Console(unittest.TestCase):
    def test_a_console_that_cannot_print_chinese_is_switched_to_utf8(self):
        class Bad:
            encoding = "ascii"
            reconfigured = None

            def reconfigure(self, **kw):
                self.reconfigured = kw

        bad, good = Bad(), mock.Mock(encoding="utf-8")
        with (
            mock.patch.object(web.sys, "stdout", bad),
            mock.patch.object(web.sys, "stderr", good),
        ):
            web._safe_console()
        self.assertEqual(
            bad.reconfigured,
            {"encoding": "utf-8", "errors": "replace", "line_buffering": True},
        )
        good.reconfigure.assert_not_called()

    def test_no_console_is_fine(self):
        with (
            mock.patch.object(web.sys, "stdout", None),
            mock.patch.object(web.sys, "stderr", None),
        ):
            self.assertIsNone(web._safe_console())

    def test_an_unknown_encoding_name_is_also_replaced(self):
        class Odd:
            encoding = "no-such-codec"
            done = False

            def reconfigure(self, **kw):
                self.done = True

        odd = Odd()
        with (
            mock.patch.object(web.sys, "stdout", odd),
            mock.patch.object(web.sys, "stderr", None),
        ):
            web._safe_console()
        self.assertTrue(odd.done)

    def test_a_stream_that_cannot_be_reconfigured_is_left_alone(self):
        class Fixed:
            encoding = "ascii"

        with (
            mock.patch.object(web.sys, "stdout", Fixed()),
            mock.patch.object(web.sys, "stderr", None),
        ):
            self.assertIsNone(web._safe_console())


if __name__ == "__main__":
    unittest.main()
