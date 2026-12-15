import datetime
import json
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from spm_report import auth, quick, ui_settings, web  # noqa: E402
from tests import test_web_boundaries as wb  # noqa: E402

try:
    from playwright.sync_api import sync_playwright
except ImportError:
    sync_playwright = None

NOW = datetime.datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
WARN = "input[name='th|速度 RMS|预警']"


@unittest.skipIf(sync_playwright is None, "没有 Playwright")
class PageScript(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pw = sync_playwright().start()
        cls.addClassCleanup(cls.pw.stop)
        try:
            cls.browser = cls.pw.chromium.launch(channel="chrome", headless=True)
        except Exception as e:
            raise unittest.SkipTest(f"没有 Chrome：{e}")
        cls.addClassCleanup(cls.browser.close)

    def setUp(self):
        self.d = Path(tempfile.mkdtemp())
        for target, name, value in ((auth, "USERS_PATH", self.d / "users.json"), (ui_settings, "PATH", self.d / "ui.json"),
                                    (web.Handler, "open_after", False), (web.Handler, "print_after", False)):
            p = mock.patch.object(target, name, value)
            p.start()
            self.addCleanup(p.stop)
        auth.set_password("admin", "pw-123456", role="admin")
        old = dict(web.STATE)
        self.addCleanup(lambda: (web.STATE.clear(), web.STATE.update(old)))
        httpd = web.serve("mock", port=0, open_browser=False)
        self.addCleanup(httpd.shutdown)
        web.STATE["source"] = wb.Src(readings={
            "M-1": [wb.vel(v, NOW + datetime.timedelta(minutes=i)) for i, v in enumerate((6.1, 5.2, 4.8))],
            "M-2": [wb.vel(1.0, NOW)]})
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
        self.p.evaluate("document.querySelectorAll('details').forEach(d => d.open = true)")

    def previewed(self, act):
        with self.p.expect_response("**/preview"):
            act()
        self.p.wait_for_timeout(50)

    def type_limit(self, text):
        self.previewed(lambda: self.p.fill(WARN, text))

    def saved(self, no=None):
        ui = ui_settings.load()
        return (ui["thresholds"] if no is None else ui["device_thresholds"][no])["速度 RMS"].get("预警")


class TypedLimits(PageScript):
    def message(self):
        return self.p.inner_text("table.th")

    def test_a_number_typed_the_chinese_or_decimal_comma_way_is_that_number(self):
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
                self.assertIn("请填数字", self.p.locator("td", has=self.p.locator(WARN)).inner_text())
                self.assertIn("仍用 4.6", self.message())
        self.p.reload()
        self.ready()
        self.assertEqual(self.p.input_value(WARN), "4.6")

    def test_the_message_is_not_hidden_behind_the_bottom_bar(self):
        box = self.p.locator(WARN)
        box.focus()
        box.evaluate("e => e.scrollIntoView({block: 'end'})")
        self.type_limit("x")
        bar = self.p.evaluate("document.getElementById('gobtn').getBoundingClientRect().top")
        low = self.p.evaluate("document.querySelector('.thbad').getBoundingClientRect().bottom")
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


if __name__ == "__main__":
    unittest.main()
