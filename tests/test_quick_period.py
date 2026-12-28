"""A saved quick report prints the period it was saved with, the same one the page
shows for those choices (story 48, ticket 27, spec S1). Every case goes through the
running web app, on the Client's real export (tests/real_export.py)."""

import datetime
import json
import threading
import unittest
from unittest import mock

from spm_report import quick, web_state
from spm_report.render_report import ITEMS
from tests.real_export import DATABASE, MACHINE
from tests.test_roundtrip import RoundTrip

TODAY = datetime.date.today()
ITEM = ITEMS[0][0]


class SavedPeriod(RoundTrip):
    def print_card(self, **period):
        card = {
            "name": "报告",
            "db": DATABASE,
            "m": [MACHINE],
            "items": [ITEM],
            "period": "range",
            **period,
        }
        self.req(
            "POST", "/quick/save", {"cards": json.dumps([card])}, self.admin
        )
        return json.loads(
            self.req("POST", "/quick/print", {"i": "0"}, self.admin)[2]
        )

    def test_blank_days_print_the_newest_reading_as_the_page_says(self):
        got = self.print_card(**{"from": "", "to": ""})
        self.assertTrue(got["ok"], got)
        self.assertEqual(
            (got["range"]["date_from"], got["range"]["date_to"]), ("", "")
        )

    def test_only_a_start_day_prints_every_reading_from_that_day_until_now(
        self,
    ):
        got = self.print_card(**{"from": "2026/11/01", "to": ""})
        self.assertTrue(got["ok"], got)
        self.assertEqual(
            (got["range"]["date_from"], got["range"]["date_to"]),
            ("2026/11/01", ""),
        )

    def test_only_an_end_day_prints_every_reading_up_to_that_day(self):
        got = self.print_card(**{"from": "", "to": "2026/11/05"})
        self.assertTrue(got["ok"], got)
        self.assertEqual(
            (got["range"]["date_from"], got["range"]["date_to"]),
            ("", "2026/11/05"),
        )

    def test_backwards_days_give_the_message_not_a_report_of_today(self):
        got = self.print_card(**{"from": "2026/11/09", "to": "2026/11/05"})
        self.assertFalse(got["ok"], got)
        self.assertIn("开始日期不能晚于结束日期", got["text"])
        self.assertNotIn("file", got)

    def test_a_day_that_cannot_be_read_gives_the_message(self):
        got = self.print_card(**{"from": "明天", "to": "2026/11/05"})
        self.assertFalse(got["ok"], got)
        self.assertIn("日期 明天 格式无效", got["text"])

    def test_two_days_keep_their_length_and_end_today(self):
        got = self.print_card(**{"from": "2026/11/01", "to": "2026/11/06"})
        start = TODAY - datetime.timedelta(days=5)
        self.assertEqual(
            (got["range"]["date_from"], got["range"]["date_to"]),
            (f"{start:%Y/%m/%d}", f"{TODAY:%Y/%m/%d}"),
        )


class PeriodLabel(RoundTrip):
    """The label above the period boxes comes from the server, which also decides
    which rows print (standards H7, ticket 14)."""

    EVERY, NEWEST = "时间段内每一次", "只一条最新值"

    def label(self, **form):
        form = dict({"db": DATABASE, "machine": MACHINE, "item": ITEM}, **form)
        got = self.req("POST", "/preview", form, self.admin)[2]
        return json.loads(got)["label"]

    def test_without_days_it_is_the_newest_value(self):
        self.assertEqual(self.label(period="range"), self.NEWEST)
        self.assertEqual(
            self.label(period="range", date_from="  ", date_to=""), self.NEWEST
        )

    def test_one_day_or_two_make_it_every_reading(self):
        for form in (
            {"date_from": "2026/11/01"},
            {"date_to": "2026/11/05"},
            {"date_from": "20261101", "date_to": "2026-11-05"},
        ):
            with self.subTest(form):
                self.assertEqual(self.label(period="range", **form), self.EVERY)

    def test_the_newest_choice_ignores_the_days(self):
        self.assertEqual(
            self.label(period="latest", date_from="2026/11/01"), self.NEWEST
        )

    def test_a_day_that_cannot_be_read_gets_no_label(self):
        self.assertEqual(self.label(period="range", date_from="明天"), "")


class OlderPreviewComesLast(RoundTrip):
    """A slow older preview must not overwrite what a newer one saved (spec S3,
    ticket 12): the page numbers its requests and the server keeps the newest."""

    def setUp(self):
        super().setUp()
        web_state.STATE.pop("newest_preview", None)

    def preview(self, seq, title, **extra):
        form = {
            "db": DATABASE,
            "machine": MACHINE,
            "item": ITEM,
            "title": title,
            **extra,
        }
        if seq is not None:
            form["seq"] = str(seq)
        self.req("POST", "/preview", form, self.admin)

    def saved_title(self):
        return json.loads((self.d / "ui.json").read_text(encoding="utf-8"))[
            "title"
        ]

    def test_the_older_request_arriving_last_changes_nothing(self):
        self.preview(2, "新的表头")
        self.preview(1, "旧的表头")
        self.assertEqual(self.saved_title(), "新的表头")

    def test_the_newer_request_arriving_last_wins(self):
        self.preview(1, "旧的表头")
        self.preview(2, "新的表头")
        self.assertEqual(self.saved_title(), "新的表头")

    def test_the_last_selection_follows_the_same_order(self):
        self.preview(5, "表头", period="range", date_from="2026/11/01")
        self.preview(4, "表头", period="latest")
        last = json.loads((self.d / "last.json").read_text(encoding="utf-8"))
        self.assertEqual(last["admin"]["period"], ["range"])

    def test_a_request_without_a_number_is_always_saved(self):
        self.preview(2, "新的表头")
        self.preview(None, "手填的表头")
        self.assertEqual(self.saved_title(), "手填的表头")

    def test_the_older_preview_still_gets_its_answer(self):
        self.preview(9, "新的表头")
        form = {"db": DATABASE, "machine": MACHINE, "item": ITEM, "seq": "3"}
        got = json.loads(self.req("POST", "/preview", form, self.admin)[2])
        self.assertGreater(got["total"], 0)

    def test_a_newer_preview_sent_while_an_older_one_saves_wins(self):
        older_is_saving, let_older_finish = threading.Event(), threading.Event()
        real_remember = quick.remember

        def stalled_remember(user, form):
            if form.get("seq") == ["1"]:
                older_is_saving.set()
                let_older_finish.wait(10)
            real_remember(user, form)

        with mock.patch.object(quick, "remember", stalled_remember):
            older = threading.Thread(target=self.preview, args=(1, "旧的表头"))
            older.start()
            self.assertTrue(older_is_saving.wait(10))
            newer = threading.Thread(target=self.preview, args=(2, "新的表头"))
            newer.start()
            newer.join(0.5)
            let_older_finish.set()
            older.join(10)
            newer.join(10)
        self.assertEqual(self.saved_title(), "新的表头")


if __name__ == "__main__":
    unittest.main()
