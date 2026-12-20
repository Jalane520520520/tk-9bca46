"""One Report request: the page's form or a Quick report card becomes the same checked request,
and making a Report takes only that request (ticket 72)."""

import datetime
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from spm_report import quick, ui_settings, web_form
from spm_report.web_routes import operator_form

TODAY = datetime.date(2026, 12, 19)
ADMIN_FORM = {
    "db": ["db1"],
    "machine": ["M-1", "M-2"],
    "item": ["速度 RMS"],
    "period": ["range"],
    "date_from": ["2026/12/01"],
    "date_to": ["2026/12/18"],
    "decimals": ["0"],
    "fmt": ["pdf"],
    "outdir": ["D:/报告"],
    "fname": ["十二月"],
    "title": ["一号泵房月报"],
    "th|速度 RMS|预警": ["4.5"],
    "th|速度 RMS|停机": ["7.1"],
}


class SavedSettings(unittest.TestCase):
    def setUp(self):
        d = Path(tempfile.mkdtemp())
        p = mock.patch.object(ui_settings, "PATH", d / "ui_settings.json")
        p.start()
        self.addCleanup(p.stop)
        ui = ui_settings.load()
        ui["title"] = "保存的标题"
        ui["thresholds"] = {"速度 RMS": {"预警": 2.8, "停机": 4.5}}
        ui_settings.save(ui)


class FromTheAdminsForm(SavedSettings):
    def test_everything_a_report_needs_is_read_once(self):
        r = web_form.read_request(ADMIN_FORM)
        self.assertEqual(
            (r.db, r.machines, r.items, r.decimals),
            ("db1", ("M-1", "M-2"), ("速度 RMS",), 0),
        )
        self.assertEqual(
            (r.period.d_from, r.period.d_to),
            (datetime.date(2026, 12, 1), datetime.date(2026, 12, 18)),
        )
        self.assertEqual(
            (r.file.is_pdf, r.file.folder, r.file.name),
            (True, "D:/报告", "十二月"),
        )
        self.assertEqual(r.title, "一号泵房月报")

    def test_the_alarm_values_typed_on_the_page_are_used(self):
        r = web_form.read_request(ADMIN_FORM)
        self.assertEqual(
            web_form.alarm_values(r)("M-1")["速度 RMS"],
            {"预警": 4.5, "停机": 7.1},
        )

    def test_it_says_that_the_admins_settings_came_with_it(self):
        self.assertTrue(web_form.read_request(ADMIN_FORM).has_admin_settings)
        plain = {k: v for k, v in ADMIN_FORM.items() if not k.startswith("th")}
        plain.pop("title")
        self.assertFalse(web_form.read_request(plain).has_admin_settings)


class FromAnOperatorsForm(SavedSettings):
    def request(self):
        return web_form.read_request(operator_form(dict(ADMIN_FORM), "db1", ""))

    def test_the_saved_title_and_alarm_values_are_used_not_the_typed_ones(self):
        r = self.request()
        self.assertIsNone(r.title)
        self.assertEqual(
            web_form.alarm_values(r)("M-1")["速度 RMS"],
            {"预警": 2.8, "停机": 4.5},
        )

    def test_an_operator_never_saves_settings_and_prints_two_decimals(self):
        r = self.request()
        self.assertFalse(r.has_admin_settings)
        self.assertEqual(r.decimals, 2)


class FromAQuickReportCard(SavedSettings):
    def card(self, **kw):
        card = {
            "name": "日报",
            "db": "db1",
            "m": ["M-1"],
            "items": ["速度 RMS"],
            "period": "latest",
            "decimals": "0",
        }
        card.update(kw)
        return quick.clean_card(card)

    def test_a_card_prints_a_pdf_with_the_saved_title_and_alarm_values(self):
        r = quick.card_request(self.card(), today=TODAY)
        self.assertTrue(r.file.is_pdf)
        self.assertIsNone(r.title)
        self.assertFalse(r.has_admin_settings)
        self.assertEqual(
            web_form.alarm_values(r)("M-1")["速度 RMS"],
            {"预警": 2.8, "停机": 4.5},
        )

    def test_a_card_and_the_same_form_ask_for_the_same_report(self):
        form = {
            "db": ["db1"],
            "machine": ["M-1"],
            "item": ["速度 RMS"],
            "period": ["latest"],
            "decimals": ["0"],
            "fmt": ["pdf"],
        }
        a = quick.card_request(self.card(), today=TODAY)
        b = web_form.read_request(form)
        for field in ("db", "machines", "items", "period", "decimals", "file"):
            self.assertEqual(getattr(a, field), getattr(b, field), field)

    def test_backwards_days_are_the_problem_in_words(self):
        r = quick.card_request(
            self.card(
                period="range", **{"from": "2026-08-20", "to": "2026-08-05"}
            ),
            today=TODAY,
        )
        self.assertEqual(r.period_problem, "开始日期不能晚于结束日期")


if __name__ == "__main__":
    unittest.main()
