import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from spm_report import auth, ui_settings, web, web_dbchoice, web_state
from spm_report.sources import mock as mock_source
from tests.browser_support import browser_channel
from tests.test_page_script import NO_CHROME

try:
    from playwright.sync_api import sync_playwright
except ImportError:
    sync_playwright = None


FIRST_PAGE_MS = 30000


@unittest.skipIf(sync_playwright is None, "没有 Playwright")
class DbSwitchE2E(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp())
        p = mock.patch.dict(mock_source._MACHINES, {"BONM": []})
        p.start()
        self.addCleanup(p.stop)
        auth.USERS_PATH = self.d / "users.json"
        auth.set_password("admin", "pw-123456", role="admin")
        web.Handler.open_after = False
        self.real_section = web_dbchoice.db_section
        self.addCleanup(setattr, web_dbchoice, "db_section", self.real_section)
        real_save = ui_settings.save
        ui_settings.save = lambda *_a, **_k: None
        self.addCleanup(setattr, ui_settings, "save", real_save)
        self.httpd = web.serve("mock", port=0, open_browser=False)
        web_state.STATE["settings"].output_dir = self.d
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()
        self.addCleanup(self.httpd.shutdown)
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
        self.p.goto(f"http://127.0.0.1:{self.httpd.server_address[1]}/")
        self.p.fill("input[name=user]", "admin")
        self.p.fill("input[name=password]", "pw-123456")
        self.p.keyboard.press("Enter")
        # A worker's first page in a fresh browser can take over 8 s while the other
        # parts run (17 s seen in CI); the steps of each test keep the 8 s limit.
        self.p.wait_for_selector("#gobtn", timeout=FIRST_PAGE_MS)
        self.p.wait_for_function(
            "document.getElementById('pages').textContent.includes('共 2 页')",
            timeout=FIRST_PAGE_MS,
        )
        self.p.evaluate(
            "document.querySelectorAll('details').forEach(d => d.open = true)"
        )

    def _docx(self):
        return list(self.d.glob("*.docx"))

    def _disabled(self):
        return self.p.eval_on_selector("#gobtn", "b => b.disabled")

    def test_slow_refresh_cannot_generate(self):
        def slow(src, db, form, role):
            time.sleep(2)
            return self.real_section(src, db, form, role)

        web_dbchoice.db_section = slow
        self.p.select_option("#dbsel", "BONM")
        self.p.wait_for_timeout(800)
        self.assertTrue(self._disabled())
        self.p.evaluate("document.getElementById('gobtn').click()")
        self.p.wait_for_function(
            "document.getElementById('pages').textContent.includes('没有设备')"
        )
        self.assertEqual(self._docx(), [])

    def _fail_refresh(self):
        self.p.route("**/devices", lambda r: r.abort())
        self.p.select_option("#dbsel", "BONM")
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
        self.p.select_option("#dbsel", "CNTV")
        self.p.wait_for_function("!document.getElementById('gobtn').disabled")
        self.p.wait_for_function(
            "document.getElementById('pages').textContent.includes('共 2 页')"
        )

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
        self.p.select_option("#dbsel", "BONM")
        self.p.wait_for_function(
            "document.querySelectorAll('input[name=machine]').length === 0"
        )
        self.assertEqual(self.p.inner_text("#dbname"), "BONM")

    def test_empty_db_explains_itself_and_cannot_generate(self):
        self.p.select_option("#dbsel", "BONM")
        self.p.wait_for_function(
            "document.getElementById('pages').textContent.includes('没有设备')"
        )
        self.assertTrue(self._disabled())
        self.assertIn("没有设备", self.p.inner_text("#preview"))

    def test_switch_back_still_generates(self):
        self.p.select_option("#dbsel", "BONM")
        self.p.wait_for_function(
            "document.querySelectorAll('input[name=machine]').length === 0"
        )
        self.p.select_option("#dbsel", "CNTV")
        self.p.wait_for_function(
            "document.getElementById('pages').textContent.includes('共 2 页')"
        )
        self.p.click("#gobtn")
        self.p.wait_for_selector(".done")
        self.assertIn("已生成 2 台", self.p.inner_text(".done"))
        self.assertEqual(len(self._docx()), 1)


if __name__ == "__main__":
    unittest.main()
