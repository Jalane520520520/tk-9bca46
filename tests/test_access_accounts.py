import datetime
import hashlib
import json
import unittest
from unittest import mock

from spm_report import auth
from tests.access_support import Isolated, tmp

D = datetime.datetime


class PasswordHash(unittest.TestCase):
    def test_it_is_pbkdf2_sha256_with_200000_rounds_as_hex(self):
        self.assertEqual(auth.ITERATIONS, 200_000)
        salt = bytes(range(16))
        got = auth._hash("pw-密码", salt)
        self.assertEqual(
            got,
            hashlib.pbkdf2_hmac(
                "sha256", "pw-密码".encode("utf-8"), salt, 200_000
            ).hex(),
        )
        self.assertRegex(got, r"^[0-9a-f]{64}$")
        self.assertNotEqual(got, auth._hash("pw-密码", salt, 1000))
        self.assertNotEqual(got, auth._hash("pw-密码!", salt))
        self.assertNotEqual(got, auth._hash("pw-密码", bytes(16)))


class Passwords(unittest.TestCase):
    def setUp(self):
        self.p = tmp() / "users.json"

    def test_a_new_account_is_an_operator_unless_a_role_is_given(self):
        auth.set_password("a", "pw-aaaaaa", path=self.p)
        auth.set_password("b", "pw-bbbbbb", role="admin", path=self.p)
        self.assertEqual(
            (
                auth.verify("a", "pw-aaaaaa", self.p),
                auth.verify("b", "pw-bbbbbb", self.p),
            ),
            ("operator", "admin"),
        )

    def test_the_file_never_has_the_password_and_each_account_has_its_own_salt(
        self,
    ):
        auth.set_password("a", "pw-aaaaaa", path=self.p)
        auth.set_password("b", "pw-aaaaaa", path=self.p)
        users = auth.load(self.p)["users"]
        self.assertNotEqual(users["a"]["salt"], users["b"]["salt"])
        self.assertNotEqual(users["a"]["hash"], users["b"]["hash"])
        self.assertEqual(len(bytes.fromhex(users["a"]["salt"])), 16)
        self.assertEqual(users["a"]["iterations"], auth.ITERATIONS)
        self.assertNotIn("pw-aaaaaa", json.dumps(users))
        self.assertNotIn("pw-aaaaaa", self.p.read_text("utf-8"))

    def test_changing_a_password_keeps_the_role_and_other_fields_unless_a_new_role_is_given(
        self,
    ):
        auth.set_password("a", "pw-aaaaaa", role="admin", path=self.p)
        data = auth.load(self.p)
        data["users"]["a"]["trial_days"] = 3
        auth.save(data, self.p)
        auth.set_password("a", "Pw-new-123", path=self.p)
        self.assertEqual(auth.verify("a", "Pw-new-123", self.p), "admin")
        self.assertIsNone(auth.verify("a", "pw-aaaaaa", self.p))
        self.assertEqual(auth.load(self.p)["users"]["a"]["trial_days"], 3)
        auth.set_password("a", "Pw-new-123", role="operator", path=self.p)
        self.assertEqual(auth.verify("a", "Pw-new-123", self.p), "operator")

    def test_a_wrong_password_an_unknown_name_and_an_empty_password_get_no_role(
        self,
    ):
        auth.set_password("a", "pw-aaaaaa", path=self.p)
        self.assertIsNone(auth.verify("a", "pw-aaaaab", self.p))
        self.assertIsNone(auth.verify("a", "", self.p))
        self.assertIsNone(auth.verify("nobody", "pw-aaaaaa", self.p))
        self.assertIsNone(auth.verify("", "", self.p))
        self.assertIsNone(auth.verify("A", "pw-aaaaaa", self.p))

    def test_an_account_made_with_another_round_count_still_opens(self):
        salt = bytes(range(16))
        auth.save(
            {
                "users": {
                    "old": {
                        "role": "operator",
                        "salt": salt.hex(),
                        "hash": auth._hash("Pw-old-1", salt, 1000),
                        "iterations": 1000,
                    },
                    "older": {
                        "role": "admin",
                        "salt": salt.hex(),
                        "hash": auth._hash("Pw-old-2", salt),
                    },
                }
            },
            self.p,
        )
        self.assertEqual(auth.verify("old", "Pw-old-1", self.p), "operator")
        self.assertEqual(auth.verify("older", "Pw-old-2", self.p), "admin")

    def test_renaming_keeps_password_role_and_place_in_the_list(self):
        for n in ("a", "b", "c"):
            auth.set_password(
                n,
                f"pw-{n}-123",
                role="admin" if n == "b" else None,
                path=self.p,
            )
        auth.rename("b", "bb", self.p)
        users = auth.load(self.p)["users"]
        self.assertEqual(list(users), ["a", "bb", "c"])
        self.assertEqual(auth.verify("bb", "pw-b-123", self.p), "admin")
        self.assertIsNone(auth.verify("b", "pw-b-123", self.p))
        auth.rename("nobody", "x", self.p)
        self.assertEqual(list(auth.load(self.p)["users"]), ["a", "bb", "c"])

    def test_deleting_removes_only_that_account_and_a_missing_one_is_fine(self):
        auth.set_password("a", "pw-aaaaaa", path=self.p)
        auth.set_password("b", "pw-bbbbbb", path=self.p)
        auth.delete("a", self.p)
        self.assertEqual(list(auth.load(self.p)["users"]), ["b"])
        auth.delete("a", self.p)
        self.assertEqual(list(auth.load(self.p)["users"]), ["b"])


class FirstSetup(unittest.TestCase):
    def setUp(self):
        self.p = tmp() / "users.json"

    def test_a_fresh_install_needs_setup_and_one_good_password_makes_the_admin_and_the_mark(
        self,
    ):
        self.assertTrue(auth.needs_setup(self.p))
        self.assertTrue(auth.setup_admin("Abcdef-12", self.p))
        self.assertEqual(auth.verify("admin", "Abcdef-12", self.p), "admin")
        self.assertEqual((self.p.parent / ".installed").read_text("utf-8"), "1")
        self.assertEqual(auth.INSTALLED_MARK, ".installed")
        self.assertFalse(auth.needs_setup(self.p))

    def test_the_password_must_meet_the_classic_rule_and_nothing_is_made_otherwise(
        self,
    ):
        with self.assertRaisesRegex(
            ValueError, "^密码不符合要求：含大写字母、符号"
        ):
            auth.setup_admin("abc123456", self.p)
        self.assertEqual(auth.load(self.p), {"users": {}})
        self.assertFalse((self.p.parent / ".installed").exists())
        self.assertTrue(auth.setup_admin("Abc-12345", self.p))

    def test_a_second_setup_changes_nothing(self):
        auth.setup_admin("Abcdef-12", self.p)
        self.assertFalse(auth.setup_admin("Zzzzzz-12", self.p))
        self.assertEqual(auth.verify("admin", "Abcdef-12", self.p), "admin")
        self.assertIsNone(auth.verify("admin", "Zzzzzz-12", self.p))

    def test_deleting_the_accounts_file_does_not_make_a_new_setup_possible(
        self,
    ):
        auth.setup_admin("Abcdef-12", self.p)
        self.p.unlink()
        self.assertFalse(auth.needs_setup(self.p))
        self.assertFalse(auth.setup_admin("Hacker-12", self.p))

    def test_any_account_means_no_setup_even_without_the_mark(self):
        auth.set_password("a", "pw-aaaaaa", path=self.p)
        self.assertFalse(auth.needs_setup(self.p))

    def test_init_makes_an_admin_with_a_random_password_once(self):
        pw = auth.init_admin(self.p)
        self.assertRegex(pw, r"^[A-Za-z0-9_-]{12}$")
        self.assertEqual(auth.verify("admin", pw, self.p), "admin")
        self.assertEqual((self.p.parent / ".installed").read_text("utf-8"), "1")
        self.assertIsNone(auth.init_admin(self.p))
        self.assertNotEqual(pw, auth.init_admin(tmp() / "users.json"))

    def test_init_does_nothing_when_there_are_accounts_or_the_mark_exists(self):
        auth.set_password("a", "pw-aaaaaa", path=self.p)
        self.assertIsNone(auth.init_admin(self.p))
        q = tmp() / "users.json"
        (q.parent / ".installed").write_text("1")
        self.assertIsNone(auth.init_admin(q))
        self.assertEqual(auth.load(q), {"users": {}})


class SetupWithCopies(Isolated):
    def test_a_reinstall_that_finds_a_copy_does_not_offer_a_new_setup(self):
        app = tmp()
        with mock.patch.object(auth, "USERS_PATH", app / "users.json"):
            self.assertTrue(auth.needs_setup())
            auth.save({"users": {}})
            self.assertFalse(auth.needs_setup())


class Trial(unittest.TestCase):
    NOW = D(2026, 8, 11, 12, 0, 0)

    def setUp(self):
        self.p = tmp() / "users.json"
        auth.add_trial("t", "Pw-trial-1", 3, self.p)

    def access(self, now, first=False):
        return auth.check_access("t", now, self.p, first)

    def user(self):
        return auth.load(self.p)["users"]["t"]

    def test_a_trial_is_an_operator_with_days_and_no_start_yet(self):
        u = self.user()
        self.assertEqual((u["role"], u["trial_days"]), ("operator", 3))
        self.assertNotIn("first_login", u)
        self.assertEqual(auth.verify("t", "Pw-trial-1", self.p), "operator")

    def test_the_days_are_a_whole_number_and_adding_again_starts_over(self):
        auth.add_trial("t", "Pw-trial-1", "5", self.p)
        self.assertEqual(self.user()["trial_days"], 5)
        self.assertEqual(self.access(self.NOW, first=True), "")
        self.assertIn("first_login", self.user())
        auth.add_trial("t", "Pw-trial-1", 2, self.p)
        self.assertNotIn("first_login", self.user())

    def test_time_left(self):
        self.assertIsNone(auth.trial_left({"role": "operator"}))
        self.assertIsNone(auth.trial_left({"trial_days": 0}))
        self.assertEqual(
            auth.trial_left({"trial_days": 3}), datetime.timedelta(days=3)
        )
        self.assertEqual(
            auth.trial_left({"trial_days": 3, "first_login": ""}),
            datetime.timedelta(days=3),
        )
        u = {"trial_days": 3, "first_login": "2026-08-11T12:00:00"}
        self.assertEqual(
            auth.trial_left(u, D(2026, 8, 12, 12, 0, 0)),
            datetime.timedelta(days=2),
        )
        self.assertEqual(
            auth.trial_left(u, D(2026, 8, 14, 13, 0, 0)),
            datetime.timedelta(hours=-1),
        )
        self.assertEqual(
            auth.trial_left(u, D(2026, 8, 14, 12, 0, 0)), datetime.timedelta(0)
        )

    def test_time_left_uses_the_clock_when_no_time_is_given(self):
        u = {
            "trial_days": 1,
            "first_login": datetime.datetime.now().isoformat(
                timespec="seconds"
            ),
        }
        left = auth.trial_left(u)
        self.assertLess(
            abs(left - datetime.timedelta(days=1)),
            datetime.timedelta(seconds=30),
        )

    def test_unknown_accounts_are_refused_with_the_plain_reason(self):
        self.assertEqual(
            auth.check_access("nobody", self.NOW, self.p), "账号不存在"
        )

    def test_the_clock_starts_at_the_first_successful_login_only(self):
        self.assertEqual(self.access(self.NOW), "")
        self.assertNotIn("first_login", self.user())
        self.assertEqual(self.access(self.NOW, first=True), "")
        self.assertEqual(self.user()["first_login"], "2026-08-11T12:00:00")
        self.assertEqual(self.access(D(2026, 8, 11, 12, 5), first=True), "")
        self.assertEqual(self.user()["first_login"], "2026-08-11T12:00:00")

    def test_the_trial_ends_exactly_when_the_days_are_used_up(self):
        self.access(self.NOW, first=True)
        end = self.NOW + datetime.timedelta(days=3)
        self.assertEqual(self.access(end - datetime.timedelta(seconds=1)), "")
        self.assertEqual(
            self.access(end), "试用期已结束，请联系供应商开通正式账号"
        )
        self.assertEqual(
            self.access(end + datetime.timedelta(days=1)),
            "试用期已结束，请联系供应商开通正式账号",
        )

    def test_a_clock_turned_back_more_than_ten_minutes_is_refused_for_a_trial_only(
        self,
    ):
        self.access(self.NOW, first=True)
        msg = "系统时间早于上次使用时间，请校正系统时间后重新登录"
        self.assertEqual(
            self.access(self.NOW - datetime.timedelta(minutes=10)), ""
        )
        self.assertEqual(
            self.access(self.NOW - datetime.timedelta(minutes=10, seconds=1)),
            msg,
        )
        self.assertEqual(
            self.access(self.NOW - datetime.timedelta(hours=5)), msg
        )
        auth.set_password("full", "Pw-full-12", path=self.p)
        self.assertEqual(
            auth.check_access(
                "full", self.NOW - datetime.timedelta(hours=5), self.p
            ),
            "",
        )

    def test_last_use_is_written_at_most_once_a_minute(self):
        self.access(self.NOW, first=True)
        self.assertEqual(auth.load(self.p)["last_seen"], "2026-08-11T12:00:00")
        self.access(self.NOW + datetime.timedelta(seconds=60))
        self.assertEqual(auth.load(self.p)["last_seen"], "2026-08-11T12:00:00")
        self.access(self.NOW + datetime.timedelta(seconds=61))
        self.assertEqual(auth.load(self.p)["last_seen"], "2026-08-11T12:01:01")

    def test_a_request_with_nothing_new_to_remember_does_not_rewrite_the_file(
        self,
    ):
        self.access(self.NOW, first=True)
        before = self.p.read_bytes()
        with mock.patch.object(auth, "save") as save:
            self.assertEqual(
                self.access(self.NOW + datetime.timedelta(seconds=30)), ""
            )
        save.assert_not_called()
        self.assertEqual(self.p.read_bytes(), before)

    def test_the_clock_of_the_computer_is_used_when_no_time_is_given(self):
        self.assertEqual(auth.check_access("t", path=self.p, first=True), "")
        first = D.fromisoformat(self.user()["first_login"])
        self.assertLess(abs(D.now() - first), datetime.timedelta(minutes=1))

    def test_the_slack_is_ten_minutes(self):
        self.assertEqual(auth.CLOCK_SLACK, datetime.timedelta(minutes=10))


if __name__ == "__main__":
    unittest.main()
