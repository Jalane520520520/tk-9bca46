"""A new password follows the classic rule: at least 8 characters, an uppercase letter,
a lowercase letter, a number and a symbol (issue #41). It is checked wherever a new
password is chosen; a password set before the rule still logs in."""

import re
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from spm_report import auth, password_rule
from tests.live_app import PASSWORD, LiveApp

WEAK = "abc123456"  # no uppercase letter, no symbol
STRONG = "Factory-2026"
MISSING = "密码不符合要求：含大写字母、符号（如 ? 或 !）"


class AdminSetsPasswords(LiveApp):
    def sudo(self, form):
        return dict(form, confirm_pw=PASSWORD)

    def test_adding_an_operator_with_a_weak_password_is_refused(self):
        got = self.req(
            "POST",
            "/admin/adduser",
            self.sudo({"name": "op2", "password": WEAK}),
            who="admin",
        )
        self.assertIn(MISSING, got.text)
        self.assertNotIn("op2", auth.load()["users"])

    def test_adding_an_operator_with_a_classic_password_works(self):
        self.req(
            "POST",
            "/admin/adduser",
            self.sudo({"name": "op2", "password": STRONG}),
            who="admin",
        )
        self.assertEqual(auth.verify("op2", STRONG), "operator")

    def test_changing_a_password_to_a_weak_one_is_refused(self):
        got = self.req(
            "POST",
            "/admin/save",
            self.sudo({"name": "op", "new": WEAK}),
            who="admin",
        )
        self.assertIn(MISSING, got.text)
        self.assertEqual(auth.verify("op", PASSWORD), "operator")

    def test_changing_a_password_to_a_classic_one_works(self):
        self.req(
            "POST",
            "/admin/save",
            self.sudo({"name": "op", "new": STRONG}),
            who="admin",
        )
        self.assertEqual(auth.verify("op", STRONG), "operator")

    def add(self, name, password, trial=""):
        return self.req(
            "POST",
            "/admin/adduser",
            self.sudo({"name": name, "password": password, "trial": trial}),
            who="admin",
        )

    def test_a_chinese_character_or_accented_letter_is_not_a_symbol(self):
        for password in ("Abcdefg1中", "Abcdefg1é"):
            self.assertIn("符号", self.add("op2", password).text)
        self.assertNotIn("op2", auth.load()["users"])

    def test_a_full_width_question_or_exclamation_mark_is_a_symbol(self):
        self.add("op2", "Abcdefg1！")
        self.assertEqual(auth.verify("op2", "Abcdefg1！"), "operator")

    def test_a_refusal_keeps_the_account_name_and_type_typed(self):
        got = self.add("小王", WEAK, trial="3")
        self.assertIn("value='小王'", got.text)
        self.assertIn("<option value=3 selected>", got.text)

    def test_a_password_set_before_the_rule_still_logs_in(self):
        auth.set_password("old", "abc123", role="operator")
        self.assertEqual(self.login_status("old", "abc123"), 200)

    def login_status(self, name, password):
        return self.req(
            "POST", "/login", {"user": name, "password": password}
        ).status


class OutsideTheWindow(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        p = mock.patch.object(auth, "USERS_PATH", Path(d.name) / "users.json")
        p.start()
        self.addCleanup(p.stop)

    def test_the_command_line_passwd_refuses_a_weak_password(self):
        auth.set_password("op", PASSWORD, role="operator")
        with (
            mock.patch("getpass.getpass", return_value=WEAK),
            self.assertRaisesRegex(SystemExit, re.escape(MISSING)),
        ):
            auth.main(["passwd", "op"])
        self.assertEqual(auth.verify("op", PASSWORD), "operator")

    def test_the_command_line_trial_refuses_a_weak_password(self):
        with (
            mock.patch("getpass.getpass", return_value=WEAK),
            self.assertRaisesRegex(SystemExit, re.escape(MISSING)),
        ):
            auth.main(["trial", "t1", "3"])
        self.assertNotIn("t1", auth.load()["users"])

    def test_the_first_admin_password_made_by_the_program_meets_the_rule(self):
        for _ in range(50):  # made at random: try it many times
            with tempfile.TemporaryDirectory() as d:
                made = auth.init_admin(Path(d) / "users.json")
                self.assertEqual(password_rule.missing(made), [], made)


class FirstUse(LiveApp):
    accounts = ()

    def setup_with(self, password):
        return self.req(
            "POST", "/setup", {"new": password, "confirm": password}
        )

    def test_a_weak_admin_password_is_refused_on_first_use(self):
        got = self.setup_with(WEAK)
        self.assertEqual(got.status, 400)
        self.assertIn(MISSING, got.text)
        self.assertTrue(auth.needs_setup())

    def test_a_classic_admin_password_is_accepted_on_first_use(self):
        self.setup_with(STRONG)
        self.assertEqual(auth.verify("admin", STRONG), "admin")


if __name__ == "__main__":
    unittest.main()
