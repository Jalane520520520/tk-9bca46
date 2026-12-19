import datetime
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from spm_report import auth, quick, ui_settings, web
from spm_report.model import Machine
from tests import web_support as wb
from tests.browser_support import browser_channel

try:
    from playwright.sync_api import sync_playwright
except ImportError:
    sync_playwright = None

NOW = datetime.datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
WARN = "input[name='th|速度 RMS|预警']"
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
            (web.Handler, "open_after", False),
            (web.Handler, "print_after", False),
        ):
            p = mock.patch.object(target, name, value)
            p.start()
            self.addCleanup(p.stop)
        auth.set_password("admin", "pw-123456", role="admin")
        old = dict(web.STATE)
        self.addCleanup(lambda: (web.STATE.clear(), web.STATE.update(old)))
        httpd = web.serve("mock", port=0, open_browser=False)
        self.addCleanup(httpd.shutdown)
        web.STATE["source"] = wb.Src(
            readings={
                "M-1": [
                    wb.vel(v, NOW + datetime.timedelta(minutes=i))
                    for i, v in enumerate((6.1, 5.2, 4.8))
                ],
                "M-2": [wb.vel(1.0, NOW)],
            }
        )
        web.STATE["settings"].output_dir = self.d
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        self.p = self.browser.new_page()
        self.addCleanup(self.p.close)
        self.p.set_default_timeout(8000)
        self.url = f"http://127.0.0.1:{httpd.server_address[1]}/"
        self.p.goto(self.url)
        self.p.fill("input[name=user]", "admin")
        self.p.fill("input[name=password]", "pw-123456")
        self.p.keyboard.press("Enter")
        self.ready()

    def ready(self):
        self.p.wait_for_selector(".sheet")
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
            else ui_settings.device_map(ui, "db1")[no]
        )["速度 RMS"].get("预警")


class TypedLimits(PageScript):
    def message(self):
        return self.p.inner_text("table.th")

    def test_a_number_typed_the_chinese_or_decimal_comma_way_is_that_number(
        self,
    ):
        for text in ("4,6", "4，6", "４.６", "4．6", "4。6", " 4.6 "):
            with self.subTest(text):
                self.type_limit("9")
                self.type_limit(text)
                self.assertEqual(self.saved(), 4.6)
                self.assertNotIn("请填数字", self.message())

    def test_other_text_says_so_at_the_box_and_the_last_limit_stays(self):
        for text in ("4.5 mm/s", "abc", "4.5.1", "1,000"):
            with self.subTest(text):
                self.type_limit("4.6")
                self.p.locator(WARN).blur()
                self.type_limit(text)
                self.assertEqual(self.saved(), 4.6)
                self.assertIn("⚠", self.p.inner_text("#preview"))
                self.assertIn(
                    "请填数字",
                    self.p.locator("td", has=self.p.locator(WARN)).inner_text(),
                )
                self.assertIn("仍用 4.6", self.message())
        self.p.reload()
        self.ready()
        self.assertEqual(self.p.input_value(WARN), "4.6")

    def test_code_that_looks_like_a_number_says_so_at_the_box(self):
        for text in ("0x10", "1e3", "0b11", "1E-3", "0o7"):
            with self.subTest(text):
                self.type_limit("4.6")
                self.p.locator(WARN).blur()
                self.type_limit(text)
                self.assertEqual(self.saved(), 4.6)
                self.assertIn("请填数字", self.message())

    def test_the_page_and_the_server_read_the_same_text_the_same_way(self):
        texts = (
            "4.6 ,5 4,6 4，6 ４.６ 4。6 +5 .5 5. -2.5 1,000 1,00 0x1F 1e3 "
            "1e+3 4.5.1 abc 5mm ٣ - . +"
        ).split(" ")
        for text in texts:
            with self.subTest(text):
                self.type_limit("9")
                self.p.locator(WARN).blur()
                self.type_limit(text)
                shown = "请填数字" in self.message()
                self.assertEqual(
                    shown, ui_settings.parse_number(text) is None, text
                )
                if not shown:
                    self.assertEqual(
                        self.saved(), ui_settings.parse_number(text)
                    )

    def test_the_message_is_not_hidden_behind_the_bottom_bar(self):
        box = self.p.locator(WARN)
        box.focus()
        box.evaluate("e => e.scrollIntoView({block: 'end'})")
        self.type_limit("x")
        bar = self.p.evaluate(
            "document.getElementById('gobtn').getBoundingClientRect().top"
        )
        low = self.p.evaluate(
            "document.querySelector('.thbad').getBoundingClientRect().bottom"
        )
        self.assertLess(low, bar)

    def test_digits_typed_before_the_wrong_key_do_not_become_the_limit(self):
        self.type_limit("4.6")
        self.p.locator(WARN).blur()
        self.type_limit("7")
        self.previewed(lambda: self.p.locator(WARN).press_sequentially("x"))
        self.assertEqual(self.saved(), 4.6)

    def test_an_emptied_box_still_removes_the_limit(self):
        self.type_limit("4.6")
        self.type_limit("x")
        self.type_limit("")
        self.assertIsNone(self.saved())
        self.assertNotIn("请填数字", self.message())

    def test_a_wrong_text_for_one_device_keeps_what_that_device_used(self):
        self.type_limit("4.6")
        self.p.select_option("#thfor", "M-1")
        self.type_limit("3")
        self.p.locator(WARN).blur()
        self.type_limit("3 mm")
        self.assertEqual((self.saved("M-1"), self.saved()), (3, 4.6))
        self.p.select_option("#thfor", "")
        self.assertEqual(self.p.input_value(WARN), "4.6")
        self.assertNotIn("请填数字", self.message())


class LimitsPerDatabase(PageScript):
    def setUp(self):
        super().setUp()
        src = web.STATE["source"]
        src.machines["db2"] = [Machine("9", "M-1", "别库同号")]
        self.type_limit("4.6")
        self.p.select_option("#thfor", "M-1")
        self.type_limit("3")
        self.p.locator(WARN).blur()

    def switch(self, db):
        with self.p.expect_response("**/devices"):
            self.p.select_option("#dbsel", db)
        self.p.wait_for_timeout(1500)

    def limits(self, db):
        return ui_settings.load()["db_device_thresholds"].get(db)

    def test_switching_the_database_does_not_carry_limits_over(self):
        self.switch("db2")
        self.assertFalse(self.limits("db2"))
        self.assertEqual(
            self.p.evaluate(
                "Object.keys(JSON.parse(document.getElementById('thall').value))"
            ),
            [""],
        )

    def test_a_slow_database_does_not_get_the_old_limits_either(self):
        real = web._db_section

        def slow(*a, **k):
            time.sleep(1)
            return real(*a, **k)

        with mock.patch.object(web, "_db_section", slow):
            self.switch("db2")
        self.assertFalse(self.limits("db2"))
        self.assertEqual(self.limits("db1")["M-1"]["速度 RMS"]["预警"], 3)

    def test_a_database_that_cannot_be_read_does_not_get_the_old_limits(self):
        web.STATE["source"].bad.add("db2")
        self.switch("db2")
        self.assertFalse(self.limits("db2"))

    def test_each_database_gets_its_own_limit_back(self):
        self.switch("db2")
        self.p.select_option("#thfor", "M-1")
        self.assertEqual(self.p.input_value(WARN), "4.6")
        self.type_limit("9")
        self.switch("db1")
        self.p.select_option("#thfor", "M-1")
        self.assertEqual(self.p.input_value(WARN), "3")
        self.assertEqual(
            (
                self.limits("db1")["M-1"]["速度 RMS"]["预警"],
                self.limits("db2")["M-1"]["速度 RMS"]["预警"],
            ),
            (3, 9),
        )


class QuickReport(PageScript):
    ALL = ["6.10", "5.20", "4.80"]

    def click_card(self, **card):
        quick.save(
            [
                dict(
                    {
                        "name": "日报",
                        "db": "db1",
                        "m": ["M-1"],
                        "items": ["速度 RMS"],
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
        return [v for v in self.ALL if v in shown], [
            v for v in self.ALL if v in printed
        ]

    def test_the_screen_shows_the_days_that_were_printed(self):
        today, old = NOW.date(), NOW.date() - datetime.timedelta(days=30)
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
                self.assertEqual(self.rows(), (self.ALL, self.ALL))
                self.assertEqual(
                    (
                        self.p.input_value("[name=date_from]"),
                        self.p.input_value("[name=date_to]"),
                    ),
                    (f"{start:%Y/%m/%d}", f"{today:%Y/%m/%d}"),
                )

    def test_a_report_saved_on_the_page_for_seven_days_prints_seven_days(self):
        today, old = NOW.date(), NOW.date() - datetime.timedelta(days=30)
        quick.save([])
        self.p.reload()
        self.ready()
        self.p.check("input[name=period][value=range]")
        self.p.uncheck("input[name=machine][value='M-2']")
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
        self.assertEqual(self.rows(), (["4.80"], ["4.80"]))
        self.assertEqual(self.p.input_value("[name=decimals]"), "2")

    def test_a_saved_date_that_cannot_be_read_says_so_and_prints_nothing(self):
        made = self.click_card(**{"from": "2026/13/01", "to": "2026/13/07"})
        self.assertFalse(made["ok"])
        self.assertIn("日期 2026/13/01 格式无效", made["text"])
        self.assertEqual(list(self.d.glob("*.pdf")), [])

    def test_the_screen_shows_the_times_that_were_printed(self):
        day = NOW.date().isoformat()
        self.click_card(
            **{
                "from": day,
                "to": day,
                "with_time": True,
                "time_from": "00:01",
                "time_to": "00:01",
            }
        )
        self.assertEqual(self.rows(), (["5.20"], ["5.20"]))
        self.assertTrue(self.p.is_checked("[name=with_time]"))

    def test_times_left_on_the_screen_do_not_stay_for_a_card_without_times(
        self,
    ):
        self.p.evaluate("""() => { var f = document.querySelector('form.side'); f.with_time.checked = true;
            f.time_from.value = '00:02'; f.time_to.value = '00:02'; f.dispatchEvent(new Event('change')); }""")
        self.p.wait_for_timeout(600)
        day = NOW.date().isoformat()
        self.click_card(**{"from": day, "to": day})
        self.assertEqual(self.rows(), (self.ALL, self.ALL))

    def test_a_card_for_the_newest_value_shows_only_that(self):
        self.click_card(period="latest")
        self.assertEqual(self.rows(), (["4.80"], ["4.80"]))

    def test_the_button_names_the_file_that_was_made(self):
        made = self.click_card(period="latest")
        self.assertTrue(made["file"].endswith(".pdf"))
        self.assertEqual(self.p.inner_text(".snack a"), "打开 PDF")


class NewestPreview(PageScript):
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

    def on_screen(self):
        counts = self.p.eval_on_selector_all(
            "span[data-m]", "e => e.map(x => [x.dataset.m, x.textContent])"
        )
        return (
            "泵二" in self.p.inner_text("#preview"),
            dict(counts),
            self.p.inner_text("#pages"),
        )

    def test_a_late_answer_to_an_older_request_draws_nothing(self):
        self.answer((2, "ok"), (0, "ok"))
        self.tick("M-1")
        self.tick("M-2")
        now = self.on_screen()
        self.assertEqual(now, (True, {"M-1": "", "M-2": "1 页"}, "共 1 页"))
        self.p.wait_for_timeout(2500)
        self.assertEqual(self.on_screen(), now)

    def test_a_late_error_of_an_older_request_is_not_shown(self):
        self.answer((2, "fail"), (0, "ok"))
        self.tick("M-1")
        self.tick("M-2")
        self.p.wait_for_timeout(2500)
        self.assertEqual(
            self.on_screen(), (True, {"M-1": "", "M-2": "1 页"}, "共 1 页")
        )

    def test_an_error_of_the_newest_request_is_shown_and_stays(self):
        self.answer((2, "ok"), (0, "fail"))
        self.tick("M-1")
        self.tick("M-2")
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
            v for v in ("6.10", "5.20", "4.80") if v in shown
        ]

    def setUp(self):
        super().setUp()
        self.p.evaluate("""() => { document.querySelectorAll('input[name=machine]').forEach(b => b.checked = b.value === 'M-1');
            document.querySelector('form.side').dispatchEvent(new Event('change')); }""")
        self.p.wait_for_timeout(600)
        self.previewed(lambda: self.p.check("input[name=period][value=range]"))

    def test_without_dates_the_label_says_the_newest_value(self):
        self.assertEqual(self.seen(), (self.NEWEST, ["4.80"]))
        self.previewed(lambda: self.p.fill("[name=date_from]", "  "))
        self.assertEqual(self.seen(), (self.NEWEST, ["4.80"]))

    def test_with_one_date_it_says_every_reading_until_the_date_is_cleared(
        self,
    ):
        for name in ("date_from", "date_to"):
            with self.subTest(name):
                self.previewed(
                    lambda: self.p.fill(f"[name={name}]", f"{NOW:%Y/%m/%d}")
                )
                self.assertEqual(
                    self.seen(), (self.EVERY, ["6.10", "5.20", "4.80"])
                )
                self.previewed(lambda: self.p.fill(f"[name={name}]", ""))
                self.assertEqual(self.seen(), (self.NEWEST, ["4.80"]))


if __name__ == "__main__":
    unittest.main()
