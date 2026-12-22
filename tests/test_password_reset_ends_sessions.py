"""A password reset ends the account's logins, and a login does not outlive its limit
(ticket 74, red team ticket 60: "Session cookie survives a password reset")."""

import datetime
import unittest
from unittest import mock

from spm_report import auth, web, web_state
from tests.live_app import PASSWORD, LiveApp

T0 = datetime.datetime(2026, 12, 21, 9, 0)


class LoginsEnd(LiveApp):
    def setUp(self):
        self.now = T0
        p = mock.patch.object(
            web.Handler, "clock", staticmethod(lambda: self.now)
        )
        p.start()
        self.addCleanup(p.stop)
        super().setUp()

    def opens_main_page(self, who) -> bool:
        got = self.req("GET", "/", who=who)
        return got.status == 200 and "name=password" not in got.text

    def reset(self, name, new="Brand-new-pw1"):
        got = self.req(
            "POST",
            "/admin/save",
            {"name": name, "new": new, "confirm_pw": PASSWORD},
            who="admin",
        )
        self.assertIn("已保存", got.text)

    def test_a_reset_password_ends_the_old_login_of_that_account(self):
        self.assertTrue(self.opens_main_page("op"))
        self.reset("op")
        self.assertFalse(self.opens_main_page("op"))
        self.assertTrue(self.opens_main_page("admin"))

    def test_the_admin_resetting_their_own_password_stays_in_but_other_logins_end(
        self,
    ):
        other = self.login("admin")  # the same Admin on another computer
        self.reset("admin")
        self.assertTrue(self.opens_main_page("admin"))
        self.cookie["other"] = other
        self.assertFalse(self.opens_main_page("other"))

    def test_a_password_set_outside_the_web_page_ends_the_login(self):
        self.assertTrue(self.opens_main_page("op"))
        auth.set_password("op", "set-from-the-command-line")
        self.assertFalse(self.opens_main_page("op"))

    def test_a_clock_set_back_does_not_stretch_a_login(self):
        self.assertTrue(self.opens_main_page("op"))
        self.now = T0 - datetime.timedelta(days=1)
        self.assertFalse(self.opens_main_page("op"))

    def test_a_login_older_than_the_limit_is_refused(self):
        limit = datetime.timedelta(seconds=web_state.KEEP_LOGIN_SECONDS)
        self.now = T0 + limit - datetime.timedelta(seconds=1)
        self.assertTrue(self.opens_main_page("op"))
        self.now = T0 + limit
        self.assertFalse(self.opens_main_page("op"))


if __name__ == "__main__":
    unittest.main()
