import datetime
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from spm_report import (
    auth,
    clock,
    config,
    quick,
    ui_settings,
    web,
    web_dbchoice,
    web_state,
)
from spm_report.config import ReportConfig
from spm_report.sources.sql import DbError
from tests import real_export
from tests.browser_support import browser_channel

try:
    from playwright.sync_api import sync_playwright
except ImportError:
    sync_playwright = None

BONM, SECOND = real_export.DATABASE, real_export.SECOND
# The recorded export's one Machine with many Readings of a point on a day: YM-7001-01 has five
# 位移 Rms Readings on 2000-01-03 (09:49, 11:48, 13:48, 15:48, 17:48) and its newest on 2026-08-11.
BUSY_MACHINE, ITEM, DAY = "YM-7001", "位移 Rms", datetime.date(2000, 1, 3)
DAY_VALUES = [
    "1.00",
    "1.82",
    "1.42",
    "1.26",
    "1.75",
]  # the five, at two decimals, by time
NEWEST_VALUE = "0.86"  # 0.8568 at 2026-08-11 14:34
WARN = "input[name='th|速度 RMS|预警']"
FIRST_PAGE_MS = 30000
NO_CHROME = "没有浏览器（Windows 用 Edge，其他用 Chrome），Playwright 打不开：{}"  # "Playwright": REQUIRE_UI fails it


@unittest.skipIf(sync_playwright is None, "没有 Playwright")
class PageScript(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pw = sync_playwright().start()
        cls.addClassCleanup(cls.pw.stop)
        try:
            cls.browser = cls.pw.chromium.launch(
                channel=browser_channel(), headless=True
            )
        except Exception as e:  # noqa: BLE001
            raise unittest.SkipTest(NO_CHROME.format(e))  # noqa: B904
        cls.addClassCleanup(cls.browser.close)

    def setUp(self):
        self.d = Path(tempfile.mkdtemp())
        for target, name, value in (
            (auth, "USERS_PATH", self.d / "users.json"),
            (ui_settings, "PATH", self.d / "ui.json"),
            (quick, "PATH", self.d / "q.json"),
            (quick, "LAST_PATH", self.d / "last.json"),
            (
                config,
                "load_report",
                lambda: ReportConfig(picture_dir=self.d / "pics"),
            ),
            (web.Handler, "open_after", False),
            (web.Handler, "print_after", False),
        ):
            p = mock.patch.object(target, name, value)
            p.start()
            self.addCleanup(p.stop)
        auth.set_password("admin", "pw-123456", role="admin")
        old = dict(web_state.STATE)
        self.addCleanup(
            lambda: (web_state.STATE.clear(), web_state.STATE.update(old))
        )
        httpd = web.serve("csv", port=0, open_browser=False)
        self.addCleanup(httpd.shutdown)
        web_state.STATE["source"] = self.make_source(self.d)
        web_state.STATE["settings"].output_dir = self.d
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        self.p = self.browser.new_page()
        self.addCleanup(self.p.close)
        self.p.set_default_timeout(8000)
        self.url = f"http://127.0.0.1:{httpd.server_address[1]}/"
        # A worker's first page in a fresh browser can take over 8 s while the other
        # parts run (seen on Windows part 5); the steps of each test keep the 8 s limit.
        self.p.goto(self.url, timeout=FIRST_PAGE_MS)
        self.p.fill("input[name=user]", "admin")
        self.p.fill("input[name=password]", "pw-123456")
        self.p.keyboard.press("Enter")
        self.ready(timeout=FIRST_PAGE_MS)

    def make_source(self, folder):
        """The data the server reads; a class that needs two Databases overrides this."""
        return real_export.real_source(folder)

    def show_only(self, machine, item=None):
        """Tick only this Machine (and only this item, when given) on the page, as a click would."""
        self.p.evaluate(
            """([m, i]) => { document.querySelectorAll('input[name=machine]').forEach(b => b.checked = b.value === m);
            if (i) document.querySelectorAll('input[name=item]').forEach(b => b.checked = b.value === i);
            document.querySelector('form.side').dispatchEvent(new Event('change')); }""",
            [machine, item],
        )
        self.p.wait_for_timeout(600)

    def ready(self, timeout=None):
        self.p.wait_for_selector(".sheet", timeout=timeout)
        self.p.evaluate(
            "document.querySelectorAll('details').forEach(d => d.open = true)"
        )

    def previewed(self, act):
        with self.p.expect_response("**/preview"):
            act()
        self.p.wait_for_timeout(50)

    def type_limit(self, text):
        self.previewed(lambda: self.p.fill(WARN, text))

    def saved(self, no=None):
        ui = ui_settings.load()
        return (
            ui["thresholds"]
            if no is None
            else ui_settings.device_map(ui, BONM)[no]
        )["速度 RMS"].get("预警")


class LimitsPerDatabase(PageScript):
    """BONM and SECOND both have the Machine real_export.MACHINE: a limit set for it in one is not the other's."""

    def make_source(self, folder):
        return real_export.Databases(folder)

    def setUp(self):
        super().setUp()
        self.type_limit("4.6")
        self.p.select_option("#thfor", real_export.MACHINE)
        self.type_limit("3")
        self.p.locator(WARN).blur()

    def switch(self, db):
        with self.p.expect_response("**/devices"):
            self.p.select_option("#dbsel", db)
        self.p.wait_for_timeout(1500)

    def limits(self, db):
        return ui_settings.load()["db_device_thresholds"].get(db)

    def test_switching_the_database_does_not_carry_limits_over(self):
        self.switch(SECOND)
        self.assertFalse(self.limits(SECOND))
        self.assertEqual(
            self.p.evaluate(
                "Object.keys(JSON.parse(document.getElementById('thall').value))"
            ),
            [""],
        )

    def test_a_slow_database_does_not_get_the_old_limits_either(self):
        real = web_dbchoice.db_section

        def slow(*a, **k):
            time.sleep(1)
            return real(*a, **k)

        with mock.patch.object(web_dbchoice, "db_section", slow):
            self.switch(SECOND)
        self.assertFalse(self.limits(SECOND))
        self.assertEqual(
            self.limits(BONM)[real_export.MACHINE]["速度 RMS"]["预警"], 3
        )

    def test_a_database_that_cannot_be_read_does_not_get_the_old_limits(self):
        # Not in the recorded export: no copy of a Database that cannot be read. The failure is the
        # DbError sources/sql.py raises; the rows stay the real ones.
        copy = web_state.STATE["source"].copies[SECOND]
        with mock.patch.object(
            copy, "list_machines", side_effect=DbError("没有权限")
        ):
            self.switch(SECOND)
        self.assertFalse(self.limits(SECOND))

    def test_each_database_gets_its_own_limit_back(self):
        self.switch(SECOND)
        self.p.select_option("#thfor", real_export.MACHINE)
        self.assertEqual(self.p.input_value(WARN), "4.6")
        self.type_limit("9")
        self.switch(BONM)
        self.p.select_option("#thfor", real_export.MACHINE)
        self.assertEqual(self.p.input_value(WARN), "3")
        self.assertEqual(
            (
                self.limits(BONM)[real_export.MACHINE]["速度 RMS"]["预警"],
                self.limits(SECOND)[real_export.MACHINE]["速度 RMS"]["预警"],
            ),
            (3, 9),
        )


class QuickReport(PageScript):
    """Today is DAY (spm_report.clock): a card of N days prints the N days up to DAY."""

    def setUp(self):
        today = mock.patch.object(clock, "today", return_value=DAY)
        today.start()
        self.addCleanup(today.stop)
        super().setUp()

    def click_card(self, **card):
        quick.save(
            [
                dict(
                    {
                        "name": "日报",
                        "db": BONM,
                        "m": [BUSY_MACHINE],
                        "items": [ITEM],
                        "period": "range",
                    },
                    **card,
                )
            ]
        )
        self.p.reload()
        self.ready()
        with self.p.expect_response("**/quick/print") as got:
            self.p.click("#qs .q .nm")
        self.p.wait_for_timeout(900)
        return got.value.json()

    def rows(self):
        import pypdfium2 as pdfium

        pdf = max(self.d.glob("*.pdf"), key=lambda f: f.stat().st_mtime)
        doc = pdfium.PdfDocument(str(pdf))
        printed = "\n".join(
            doc[i].get_textpage().get_text_range() for i in range(len(doc))
        )
        doc.close()
        shown = self.p.inner_text("#preview")
        values = DAY_VALUES + [NEWEST_VALUE]
        return [v for v in values if v in shown], [
            v for v in values if v in printed
        ]

    def test_the_screen_shows_the_days_that_were_printed(self):
        today, old = DAY, DAY - datetime.timedelta(days=30)
        for a, b, start in (
            (today, today, today),
            (
                old,
                old + datetime.timedelta(days=2),
                today - datetime.timedelta(days=2),
            ),
        ):
            with self.subTest(a.isoformat()):
                self.click_card(**{"from": a.isoformat(), "to": b.isoformat()})
                self.assertEqual(self.rows(), (DAY_VALUES, DAY_VALUES))
                self.assertEqual(
                    (
                        self.p.input_value("[name=date_from]"),
                        self.p.input_value("[name=date_to]"),
                    ),
                    (f"{start:%Y/%m/%d}", f"{today:%Y/%m/%d}"),
                )

    def test_a_report_saved_on_the_page_for_seven_days_prints_seven_days(self):
        today, old = DAY, DAY - datetime.timedelta(days=30)
        quick.save([])
        self.p.reload()
        self.ready()
        self.p.check("input[name=period][value=range]")
        self.p.uncheck(f"input[name=machine][value='{real_export.MACHINE}']")
        self.p.fill("[name=date_from]", f"{old:%Y/%m/%d}")
        self.p.fill(
            "[name=date_to]", f"{old + datetime.timedelta(days=6):%Y/%m/%d}"
        )
        self.p.click("#qadd")
        with self.p.expect_response("**/quick/save"):
            self.p.press("#qs .q.new input", "Enter")
        self.assertIn("最近 7 天", self.p.inner_text("#qs .q .nm"))
        with self.p.expect_response("**/quick/print") as got:
            self.p.click("#qs .q .nm")
        self.assertTrue(got.value.json()["ok"], got.value.json())
        self.p.wait_for_timeout(900)
        self.assertEqual(
            (
                self.p.input_value("[name=date_from]"),
                self.p.input_value("[name=date_to]"),
            ),
            (
                f"{today - datetime.timedelta(days=6):%Y/%m/%d}",
                f"{today:%Y/%m/%d}",
            ),
        )

    def set_decimals(self, value):
        self.p.evaluate(
            """v => { var s = document.querySelector('[name=decimals]'); s.value = v;
            s.dispatchEvent(new Event('change', {bubbles: true})); }""",
            value,
        )

    def test_a_report_saved_on_the_page_with_whole_numbers_prints_whole_numbers(
        self,
    ):
        quick.save([])
        self.p.reload()
        self.ready()
        self.show_only(BUSY_MACHINE, ITEM)
        self.set_decimals("0")
        self.p.click("#qadd")
        with self.p.expect_response("**/quick/save"):
            self.p.press("#qs .q.new input", "Enter")
        self.set_decimals("2")
        with self.p.expect_response("**/quick/print") as got:
            self.p.click("#qs .q .nm")
        self.assertTrue(got.value.json()["ok"], got.value.json())
        self.p.wait_for_timeout(900)
        self.assertEqual(self.rows(), ([], []))
        self.assertEqual(self.p.input_value("[name=decimals]"), "0")

    def test_an_older_card_prints_and_shows_two_decimals(self):
        self.set_decimals("0")
        self.click_card(period="latest")
        self.set_decimals("0")
        with self.p.expect_response("**/quick/print"):
            self.p.click("#qs .q .nm")
        self.p.wait_for_timeout(900)
        self.assertEqual(self.rows(), ([NEWEST_VALUE], [NEWEST_VALUE]))
        self.assertEqual(self.p.input_value("[name=decimals]"), "2")

    def test_a_saved_date_that_cannot_be_read_says_so_and_prints_nothing(self):
        made = self.click_card(**{"from": "2026/13/01", "to": "2026/13/07"})
        self.assertFalse(made["ok"])
        self.assertIn("日期 2026/13/01 格式无效", made["text"])
        self.assertEqual(list(self.d.glob("*.pdf")), [])

    def test_the_screen_shows_the_times_that_were_printed(self):
        day = DAY.isoformat()
        self.click_card(
            **{
                "from": day,
                "to": day,
                "with_time": True,
                "time_from": "11:00",
                "time_to": "12:00",
            }
        )
        self.assertEqual(self.rows(), (["1.82"], ["1.82"]))
        self.assertTrue(self.p.is_checked("[name=with_time]"))

    def test_times_left_on_the_screen_do_not_stay_for_a_card_without_times(
        self,
    ):
        self.p.evaluate("""() => { var f = document.querySelector('form.side'); f.with_time.checked = true;
            f.time_from.value = '13:00'; f.time_to.value = '14:00'; f.dispatchEvent(new Event('change')); }""")
        self.p.wait_for_timeout(600)
        day = DAY.isoformat()
        self.click_card(**{"from": day, "to": day})
        self.assertEqual(self.rows(), (DAY_VALUES, DAY_VALUES))

    def test_a_card_for_the_newest_value_shows_only_that(self):
        self.click_card(period="latest")
        self.assertEqual(self.rows(), ([NEWEST_VALUE], [NEWEST_VALUE]))

    def test_the_button_names_the_file_that_was_made(self):
        made = self.click_card(period="latest")
        self.assertTrue(made["file"].endswith(".pdf"))
        self.assertEqual(self.p.inner_text(".snack a"), "打开 PDF")


class NewestPreview(PageScript):
    """The page asks for BUSY_MACHINE, then for LATER (熔融泵齿轮箱); only the second answer may be drawn.
    D-00001 has no Readings in the export, so its count says 无数据 whatever is ticked."""

    LATER = "PG-7006"
    SECOND_ASKED = {
        BUSY_MACHINE: "",
        real_export.MACHINE: "",
        LATER: "1 页",
        "D-00001": "无数据",
    }

    def answer(self, *plan):
        """Hold every /preview; each item is (delay in seconds, "ok" or "fail") for that request."""
        js = """plan => { var real = window.fetch; window.fetch = function (url, o) {
            if (url !== '/preview' || !plan.length) return real.apply(this, arguments);
            var step = plan.shift(), got = real.apply(this, arguments);
            return new Promise(function (ok, no) { setTimeout(function () {
                step[1] === 'fail' ? no(new TypeError('offline')) : got.then(ok, no); }, step[0] * 1000); }); }; }"""
        self.p.evaluate(js, [list(x) for x in plan])

    def tick(self, no):
        self.p.evaluate(
            """no => { document.querySelectorAll('input[name=machine]').forEach(b => b.checked = b.value === no);
            document.querySelector('form.side').dispatchEvent(new Event('change')); }""",
            no,
        )
        self.p.wait_for_timeout(400)

    def drawn(self, pages):
        """Wait until the newest answer is on screen; a fixed wait is too short on a busy runner."""
        self.p.wait_for_function(
            "t => document.querySelector('#pages').textContent === t",
            arg=pages,
            timeout=1500,
        )

    def on_screen(self):
        counts = self.p.eval_on_selector_all(
            "span[data-m]", "e => e.map(x => [x.dataset.m, x.textContent])"
        )
        return (
            "熔融泵齿轮箱" in self.p.inner_text("#preview"),
            dict(counts),
            self.p.inner_text("#pages"),
        )

    def test_a_late_answer_to_an_older_request_draws_nothing(self):
        self.answer((2, "ok"), (0, "ok"))
        self.tick(BUSY_MACHINE)
        self.tick(self.LATER)
        self.drawn("共 1 页")
        now = self.on_screen()
        self.assertEqual(now, (True, self.SECOND_ASKED, "共 1 页"))
        self.p.wait_for_timeout(2500)
        self.assertEqual(self.on_screen(), now)

    def test_a_late_error_of_an_older_request_is_not_shown(self):
        self.answer((2, "fail"), (0, "ok"))
        self.tick(BUSY_MACHINE)
        self.tick(self.LATER)
        self.p.wait_for_timeout(2500)
        self.assertEqual(self.on_screen(), (True, self.SECOND_ASKED, "共 1 页"))

    def test_an_error_of_the_newest_request_is_shown_and_stays(self):
        self.answer((2, "ok"), (0, "fail"))
        self.tick(BUSY_MACHINE)
        self.tick(self.LATER)
        self.drawn("预览加载失败，请稍后重试")
        self.assertEqual(
            self.p.inner_text("#pages"), "预览加载失败，请稍后重试"
        )
        self.p.wait_for_timeout(2500)
        self.assertEqual(
            self.p.inner_text("#pages"), "预览加载失败，请稍后重试"
        )


class PeriodLabel(PageScript):
    EVERY, NEWEST = "时间段内每一次", "只一条最新值"

    def seen(self):
        shown = self.p.inner_text("#preview")
        return self.p.inner_text("#s_t"), [
            v for v in DAY_VALUES + [NEWEST_VALUE] if v in shown
        ]

    def setUp(self):
        super().setUp()
        self.show_only(BUSY_MACHINE, ITEM)
        self.previewed(lambda: self.p.check("input[name=period][value=range]"))

    def test_without_dates_the_label_says_the_newest_value(self):
        self.assertEqual(self.seen(), (self.NEWEST, [NEWEST_VALUE]))
        self.previewed(lambda: self.p.fill("[name=date_from]", "  "))
        self.assertEqual(self.seen(), (self.NEWEST, [NEWEST_VALUE]))

    def test_with_one_date_it_says_every_reading_until_the_date_is_cleared(
        self,
    ):
        for name, values in (
            ("date_from", DAY_VALUES + [NEWEST_VALUE]),
            ("date_to", DAY_VALUES),
        ):
            with self.subTest(name):
                self.previewed(
                    lambda: self.p.fill(f"[name={name}]", f"{DAY:%Y/%m/%d}")
                )
                self.assertEqual(self.seen(), (self.EVERY, values))
                self.previewed(lambda: self.p.fill(f"[name={name}]", ""))
                self.assertEqual(self.seen(), (self.NEWEST, [NEWEST_VALUE]))


if __name__ == "__main__":
    unittest.main()
