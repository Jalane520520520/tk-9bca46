"""The typed boxes of the main page, driven in a real browser (ticket 52, H17).

The time box and the date box are typed into key by key, the way a person does,
and read back from the page. The Alarm-value boxes are typed the same way in
tests/test_page_script.py::TypedLimits.
"""

import re
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from tests.browser_support import browser_channel
from tests.test_page_script import PageScript


class TypedBox(PageScript):
    def setUp(self):
        super().setUp()
        self.p.check("input[name=period][value=range]")
        self.p.check("input[name=with_time]")

    def type_into(self, name, text):
        box = self.p.locator(f"input[name={name}]")
        box.fill("")
        box.click()
        box.press_sequentially(text)
        box.blur()
        return box.input_value()

    def fits(self, name):
        width, room = self.p.locator(f"input[name={name}]").evaluate(
            "e => [e.scrollWidth, e.clientWidth]"
        )
        self.assertLessEqual(width, room, f"{name} is cut: {width} > {room}")

    def page_says(self, text):
        self.p.wait_for_function(
            "t => document.getElementById('pages').textContent.includes(t)",
            arg=text,
        )


class TheBrowser(PageScript):
    def test_the_page_runs_in_the_browser_that_was_chosen(self):
        agent = self.p.evaluate("navigator.userAgent")
        # Edge announces itself as "Edg/", Chrome never does.
        self.assertEqual("Edg/" in agent, browser_channel() == "msedge", agent)


class TimeBox(TypedBox):
    def test_typed_digits_become_a_24_hour_time(self):
        for typed, shown in (
            ("930", "09:30"),
            ("1530", "15:30"),
            ("2359", "23:59"),
            ("0000", "00:00"),
        ):
            with self.subTest(typed):
                self.assertEqual(self.type_into("time_from", typed), shown)

    def test_an_hour_past_23_is_refused(self):
        shown = self.type_into("time_from", "3203")
        self.assertNotEqual(shown, "32:03")
        self.assertRegex(shown, r"^([01]\d|2[0-3]):[0-5]\d$")

    def test_a_time_not_typed_to_the_end_is_named_on_the_page(self):
        self.type_into("date_from", "20261218")
        shown = self.type_into("time_from", "9")
        self.page_says(f"时间 {shown} 格式无效")

    def test_a_whole_time_shows_in_full(self):
        for typed in ("0330", "2359"):
            with self.subTest(typed):
                self.type_into("time_to", typed)
                self.fits("time_to")


class DateBox(TypedBox):
    def test_a_typed_date_becomes_year_month_day(self):
        for typed, shown in (
            ("20261218", "2026/12/18"),
            ("2026-1-5", "2026/01/05"),
            ("2026.12.05", "2026/12/05"),
            ("2026/12/1", "2026/12/01"),
        ):
            with self.subTest(typed):
                self.assertEqual(self.type_into("date_from", typed), shown)

    def test_a_date_that_does_not_exist_is_refused(self):
        for typed in ("20261340", "2026/02/30", "abc"):
            with self.subTest(typed):
                shown = self.type_into("date_from", typed)
                self.page_says(f"日期 {shown} 格式无效")

    def test_a_whole_date_shows_in_full(self):
        self.type_into("date_to", "20261218")
        self.fits("date_to")
        self.assertTrue(
            re.fullmatch(
                r"\d{4}/\d{2}/\d{2}", self.p.input_value("input[name=date_to]")
            )
        )


if __name__ == "__main__":
    unittest.main()
