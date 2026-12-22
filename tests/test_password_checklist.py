"""While a new password is typed, the 5 rules of the classic rule sit under the box:
each turns green when met, and the save button works only when all 5 are (issue #41).
Typed into the real pages, the way the Admin does it."""

import unittest

from playwright.sync_api import sync_playwright

from spm_report import password_rule
from tests.browser_support import browser_channel
from tests.live_app import LiveApp

RULES = len(password_rule.RULES)


class ChecklistPage(LiveApp):
    """A browser on the running app; no tests of its own."""

    @classmethod
    def setUpClass(cls):
        cls.pw = sync_playwright().start()
        cls.addClassCleanup(cls.pw.stop)
        cls.browser = cls.pw.chromium.launch(
            channel=browser_channel(), headless=True
        )
        cls.addClassCleanup(cls.browser.close)

    def open(self, path, who=None):
        context = self.browser.new_context()
        self.addCleanup(context.close)
        page = context.new_page()
        base = f"http://127.0.0.1:{self.port}"
        if (
            who
        ):  # logged in already (LiveApp): no main page, so no preview still
            # writing to the test's folder when it is removed (Windows refused, CI)
            name, value = self.cookie[who].split("=", 1)
            context.add_cookies([{"name": name, "value": value, "url": base}])
        page.goto(base + path)
        return page

    def met(self, page):
        return page.locator(".pwr li.ok").count()

    def check_box(self, page, box, button):
        self.assertEqual(page.locator(".pwr li").count(), RULES)
        page.fill(box, "abc")
        self.assertEqual(self.met(page), 1)  # a lowercase letter
        self.assertTrue(page.locator(button).is_disabled())
        page.fill(box, "abc123456")
        self.assertEqual(self.met(page), 3)  # 8 long, lowercase, number
        self.assertTrue(page.locator(button).is_disabled())
        page.fill(box, "Factory-2026")
        self.assertEqual(self.met(page), RULES)
        self.assertTrue(page.locator(button).is_enabled())


class AdminChecklist(ChecklistPage):
    def test_adding_an_operator_unlocks_only_when_all_rules_are_met(self):
        page = self.open("/admin?edit=%2B", who="admin")
        self.check_box(page, "input[name=password]", ".ar.ed button.go")

    def test_changing_a_password_unlocks_only_when_all_rules_are_met(self):
        page = self.open("/admin?edit=op", who="admin")
        self.check_box(page, "input[name=new]", ".ar.ed button.go")

    def test_the_list_counts_like_the_program_does(self):
        page = self.open("/admin?edit=%2B", who="admin")
        box, go = "input[name=password]", ".ar.ed button.go"
        for typed in ("Ab1!😀😀", "Abcdefg1中"):  # 6 long; 中 is no symbol
            page.fill(box, typed)
            self.assertEqual(self.met(page), RULES - 1, typed)
            self.assertTrue(page.locator(go).is_disabled(), typed)
        page.fill(box, "Abcdefg1！")
        self.assertEqual(self.met(page), RULES)

    def test_leaving_the_new_password_empty_still_saves_a_rename(self):
        page = self.open("/admin?edit=op", who="admin")
        page.fill("input[name=new]", "")
        self.assertTrue(page.locator(".ar.ed button.go").is_enabled())


class FirstUseChecklist(ChecklistPage):
    accounts = ()

    def test_the_first_use_page_unlocks_only_when_all_rules_are_met(self):
        page = self.open("/")
        self.check_box(page, "input[name=new]", "form button")


class ForgottenChecklist(ChecklistPage):
    def test_the_forgotten_password_page_unlocks_only_when_all_rules_are_met(
        self,
    ):
        page = self.open("/forgot")
        self.check_box(page, "input[name=new]", "form button")


if __name__ == "__main__":
    unittest.main()
