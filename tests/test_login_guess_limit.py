"""Wrong passwords for one account are limited (ticket 73, red team ticket 60:
"No limit on login guesses"). After LIMIT wrong passwords in a row the account must
wait; the right password is refused until the wait ends, on the login page and in the
Admin's password dialog alike, and a restart of the app does not reset the count."""

import concurrent.futures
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

    def test_made_up_names_cannot_push_a_waiting_account_out(self):
        for i in range(login_guard.LIMIT):
            self.guess("admin", f"wrong{i}")
        for i in range(250):
            self.guess(f"nobody{i}", "x")
        self.assertEqual(self.guess("admin", PASSWORD).status, 429)

    def test_a_burst_of_guesses_at_once_gets_no_more_than_the_limit(self):
        with concurrent.futures.ThreadPoolExecutor(20) as pool:
            codes = list(
                pool.map(
                    lambda i: self.guess("admin", f"wrong{i}").status, range(20)
                )
            )
        self.assertEqual(codes.count(401), login_guard.LIMIT)
        self.assertEqual(codes.count(429), 20 - login_guard.LIMIT)

    def test_a_damaged_entry_in_the_count_file_does_not_stop_login(self):
        (self.d / "login_guard.json").write_text(
            '{"admin": {"fails": "x", "until": "not a time"}}', "utf-8"
        )
        self.assertEqual(self.guess("admin", PASSWORD).status, 200)

    def test_a_deleted_account_leaves_no_wait_for_a_new_one_of_that_name(self):
        for i in range(login_guard.LIMIT):
            self.guess("op", f"wrong{i}")
        sudo = {"confirm_pw": PASSWORD}
        self.req("POST", "/admin/delete", dict(sudo, name="op"), who="admin")
        self.req(
            "POST",
            "/admin/adduser",
            dict(sudo, name="op", password=PASSWORD),
            who="admin",
        )
        self.assertEqual(self.guess("op", PASSWORD).status, 200)

    def test_guesses_at_a_name_before_it_exists_do_not_pass_to_the_new_account(
        self,
    ):
        for i in range(login_guard.LIMIT):
            self.guess("op2", f"wrong{i}")
        self.req(
            "POST",
            "/admin/adduser",
            {"name": "op2", "password": PASSWORD, "confirm_pw": PASSWORD},
            who="admin",
        )
        self.assertEqual(self.guess("op2", PASSWORD).status, 200)

    def test_the_admin_password_dialog_has_the_same_limit(self):
        form = {"name": "op", "new": "Brand-new-pw1"}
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
        self.assertNotIn("请输入您的密码", got.text)  # one line: the wait only
        self.assertNotIn("已保存", got.text)

    def test_the_admin_password_dialog_works_again_after_the_wait(self):
        form = {"name": "op", "new": "Brand-new-pw1"}
        for i in range(login_guard.LIMIT):
            self.req(
                "POST",
                "/admin/save",
                dict(form, confirm_pw=f"wrong{i}"),
                who="admin",
            )
        self.now += login_guard.WAIT
        got = self.req(
            "POST", "/admin/save", dict(form, confirm_pw=PASSWORD), who="admin"
        )
        self.assertIn("op：密码已保存", got.text)


if __name__ == "__main__":
    unittest.main()
