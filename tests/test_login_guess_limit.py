"""Wrong passwords for one account are limited (ticket 73, red team ticket 60:
"No limit on login guesses"). After LIMIT wrong passwords in a row the account must
wait; the right password is refused until the wait ends, on the login page and in the
Admin's password dialog alike, and a restart of the app does not reset the count."""

import datetime
import unittest
from unittest import mock

from spm_report import login_guard, web
from tests.live_app import PASSWORD, LiveApp

T0 = datetime.datetime(2026, 12, 21, 9, 0)
LOCKED = "密码错误次数过多，请 5 分钟后再试。"


class GuessLimit(LiveApp):
    def setUp(self):
        self.now = T0
        p = mock.patch.object(
            web.Handler, "clock", staticmethod(lambda: self.now)
        )
        p.start()
        self.addCleanup(p.stop)
        super().setUp()

    def guess(self, who, password):
        return self.req("POST", "/login", {"user": who, "password": password})

    def test_thirty_wrong_guesses_then_the_right_password_is_refused(self):
        codes = [self.guess("admin", f"wrong{i}").status for i in range(30)]
        self.assertIn(401, codes)
        got = self.guess("admin", PASSWORD)
        self.assertEqual(got.status, 429)
        self.assertIn(LOCKED, got.text)
        self.assertEqual(got.cookie, "")

    def test_the_wait_ends_and_the_right_password_works_again(self):
        for i in range(login_guard.LIMIT):
            self.guess("admin", f"wrong{i}")
        self.now = T0 + login_guard.WAIT - datetime.timedelta(seconds=1)
        self.assertEqual(self.guess("admin", PASSWORD).status, 429)
        self.now = T0 + login_guard.WAIT
        self.assertEqual(self.guess("admin", PASSWORD).status, 200)

    def test_a_right_password_before_the_limit_starts_the_count_again(self):
        for _ in range(3):
            for i in range(login_guard.LIMIT - 1):
                self.guess("op", f"wrong{i}")
            self.assertEqual(self.guess("op", PASSWORD).status, 200)

    def test_one_account_waiting_does_not_stop_another(self):
        for i in range(login_guard.LIMIT):
            self.guess("admin", f"wrong{i}")
        self.assertEqual(self.guess("op", PASSWORD).status, 200)

    def test_the_count_survives_a_restart_of_the_app(self):
        for i in range(login_guard.LIMIT):
            self.guess("admin", f"wrong{i}")
        self.start(restart=True)
        self.assertEqual(self.guess("admin", PASSWORD).status, 429)

    def test_the_admin_password_dialog_has_the_same_limit(self):
        form = {"name": "op", "new": "brand-new-pw"}
        for i in range(login_guard.LIMIT):
            got = self.req(
                "POST",
                "/admin/save",
                dict(form, confirm_pw=f"wrong{i}"),
                who="admin",
            )
            self.assertEqual(got.status, 403)
        got = self.req(
            "POST", "/admin/save", dict(form, confirm_pw=PASSWORD), who="admin"
        )
        self.assertEqual(got.status, 403)
        self.assertIn(LOCKED, got.text)
        self.assertNotIn("已保存", got.text)


if __name__ == "__main__":
    unittest.main()
