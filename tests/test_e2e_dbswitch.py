"""Switching the Database in the browser, on the Client's real Databases (tests/real_export.py).

The server lists BONM, the recorded export, and SITEDB with its Machines taken out: no recording
holds a Database without Machines, so this one is made from the real one (the case is listed in
ticket 37)."""

import sys
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from spm_report import web_dbchoice
from tests.browser_support import browser_channel
from tests.live_app import PASSWORD, LiveApp
from tests.real_export import DATABASE, SECOND, Databases
from tests.test_page_script import NO_CHROME

try:
    from playwright.sync_api import sync_playwright
except ImportError:
    sync_playwright = None


FIRST_PAGE_MS = 30000
PAGES_KNOWN = "/共 \\d+ 页/.test(document.getElementById('pages').textContent)"


def second_without_machines(folder) -> Databases:
    databases = Databases(folder)
    listed = databases.list_machines
    databases.list_machines = lambda db: [] if db == SECOND else listed(db)
    return databases


@unittest.skipIf(sync_playwright is None, "没有 Playwright")
class DbSwitchE2E(LiveApp):
    def make_source(self, folder):
        return second_without_machines(folder)

    def setUp(self):
        super().setUp()
        self.real_section = web_dbchoice.db_section
        self.addCleanup(setattr, web_dbchoice, "db_section", self.real_section)
        self.pw = sync_playwright().start()
        self.addCleanup(self.pw.stop)
        try:
            self.browser = self.pw.chromium.launch(
                channel=browser_channel(), headless=True
            )
        except Exception as e:  # noqa: BLE001
            self.skipTest(NO_CHROME.format(e))
        self.addCleanup(self.browser.close)
        self.p = self.browser.new_page()
        self.p.set_default_timeout(8000)
        self.p.goto(f"http://127.0.0.1:{self.port}/")
        self.p.fill("input[name=user]", "admin")
        self.p.fill("input[name=password]", PASSWORD)
        self.p.keyboard.press("Enter")
        # A worker's first page in a fresh browser can take over 8 s while the other
        # parts run (17 s seen in CI); the steps of each test keep the 8 s limit.
        self.p.wait_for_selector("#gobtn", timeout=FIRST_PAGE_MS)
        self.p.wait_for_function(PAGES_KNOWN, timeout=FIRST_PAGE_MS)
        self.p.evaluate(
            "document.querySelectorAll('details').forEach(d => d.open = true)"
        )

    def with_readings(self):
        """How many Machines of DATABASE a Report is made for: those that have Readings."""
        return sum(
            web_dbchoice.has_data(self.src, DATABASE, m)
            for m in self.src.list_machines(DATABASE)
        )

    def _docx(self):
        return list((self.d / "out").glob("*.docx"))

    def _disabled(self):
        return self.p.eval_on_selector("#gobtn", "b => b.disabled")

    def test_slow_refresh_cannot_generate(self):
        def slow(src, db, form, role):
            time.sleep(2)
            return self.real_section(src, db, form, role)

        web_dbchoice.db_section = slow
        self.p.select_option("#dbsel", SECOND)
        self.p.wait_for_timeout(800)
        self.assertTrue(self._disabled())
        self.p.evaluate("document.getElementById('gobtn').click()")
        self.p.wait_for_function(
            "document.getElementById('pages').textContent.includes('没有设备')"
        )
        self.assertEqual(self._docx(), [])

    def _fail_refresh(self):
        self.p.route("**/devices", lambda r: r.abort())
        self.p.select_option("#dbsel", SECOND)
        self.p.wait_for_function(
            "document.getElementById('pages').textContent.includes('无法读取设备列表')"
        )

    def test_failed_refresh_cannot_generate(self):
        self._fail_refresh()
        self.assertEqual(
            self.p.locator("input[name=machine]:checked").count(), 0
        )
        self.assertTrue(self._disabled())
        self.p.wait_for_timeout(1000)
        self.assertIn("无法读取设备列表", self.p.inner_text("#pages"))
        self.assertEqual(self._docx(), [])

    def test_retry_after_failure_recovers(self):
        self._fail_refresh()
        self.p.unroute("**/devices")
        self.p.select_option("#dbsel", DATABASE)
        self.p.wait_for_function("!document.getElementById('gobtn').disabled")
        self.p.wait_for_function(PAGES_KNOWN)

    def test_confirm_button_retries_same_db_after_failure(self):
        self._fail_refresh()
        self.p.unroute("**/devices")
        self.p.click("#dbgo")
        self.p.wait_for_function(
            "document.getElementById('pages').textContent.includes('没有设备')"
        )
        self.assertNotIn("无法读取设备列表", self.p.inner_text("#pages"))

    def test_restored_page_does_not_keep_button_disabled(self):
        self.p.evaluate("""document.getElementById('gobtn').disabled = true;
            window.dispatchEvent(new PageTransitionEvent('pageshow', {persisted: true}))""")
        self.assertFalse(self._disabled())

    def test_generate_button_opts_out_of_form_restore(self):
        self.assertEqual(self.p.get_attribute("#gobtn", "autocomplete"), "off")

    def test_header_follows_selected_db(self):
        self.p.select_option("#dbsel", SECOND)
        self.p.wait_for_function(
            "document.querySelectorAll('input[name=machine]').length === 0"
        )
        self.assertEqual(self.p.inner_text("#dbname"), SECOND)

    def test_empty_db_explains_itself_and_cannot_generate(self):
        self.p.select_option("#dbsel", SECOND)
        self.p.wait_for_function(
            "document.getElementById('pages').textContent.includes('没有设备')"
        )
        self.assertTrue(self._disabled())
        self.assertIn("没有设备", self.p.inner_text("#preview"))

    def test_switching_back_lists_the_machines_of_that_database(self):
        self.p.select_option("#dbsel", SECOND)
        self.p.wait_for_function(
            "document.querySelectorAll('input[name=machine]').length === 0"
        )
        self.p.select_option("#dbsel", DATABASE)
        self.p.wait_for_selector("input[name=machine][value='D-00001']")
        listed = self.p.eval_on_selector_all(
            "input[name=machine]", "boxes => boxes.map(b => b.value)"
        )
        self.assertEqual(
            listed, [m.no for m in self.src.list_machines(DATABASE)]
        )

    def test_switch_back_still_generates(self):
        self.p.select_option("#dbsel", SECOND)
        self.p.wait_for_function(
            "document.querySelectorAll('input[name=machine]').length === 0"
        )
        self.p.select_option("#dbsel", DATABASE)
        self.p.wait_for_function(PAGES_KNOWN)
        self.p.click("#gobtn")
        self.p.wait_for_selector(".done")
        self.assertIn(
            f"已生成 {self.with_readings()} 台", self.p.inner_text(".done")
        )
        self.assertEqual(len(self._docx()), 1)


if __name__ == "__main__":
    unittest.main()
