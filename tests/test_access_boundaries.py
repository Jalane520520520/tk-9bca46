import base64
import contextlib
import datetime
import hashlib
import io
import json
import os
import shutil
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from spm_report import auth, config
from spm_report import license as lic

A, B = "AAAA-1111-BBBB-2222", "CCCC-3333-DDDD-4444"
D = datetime.datetime


def tmp() -> Path:
    d = Path(tempfile.mkdtemp())
    return d


def pub_of(key) -> str:
    return base64.b64encode(
        key.public_key().public_bytes(
            serialization.Encoding.Raw, serialization.PublicFormat.Raw
        )
    ).decode()


def issue(
    key,
    customer="某某公司",
    machine=A,
    expires=None,
    serial="S0001",
    reset=False,
    issued="2026-01-01",
    **extra,
) -> dict:
    data = {
        "customer": customer,
        "machine": machine,
        "issued": issued,
        "expires": expires,
        "serial": serial,
    }
    if reset:
        data["reset_admin"] = True
    data.update(extra)
    data["signature"] = base64.b64encode(
        key.sign(lic.payload_bytes(data))
    ).decode()
    return data


class Isolated(unittest.TestCase):
    def setUp(self):
        self.pd, self.state = tmp(), tmp()
        env = mock.patch.dict(
            os.environ,
            {"ProgramData": str(self.pd), "SPM_STATE_DIR": str(self.state)},
        )
        env.start()
        self.addCleanup(env.stop)
        os.environ.pop("LOCALAPPDATA", None)
        for d in (self.pd, self.state):
            self.addCleanup(shutil.rmtree, d, True)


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


class Mirrors(Isolated):
    def test_only_the_real_accounts_file_has_copies_outside_the_install_folder(
        self,
    ):
        self.assertEqual(auth._mirrors(tmp() / "users.json"), [])
        with mock.patch.object(auth, "USERS_PATH", tmp() / "users.json"):
            got = auth._mirrors(auth.USERS_PATH)
        self.assertEqual(
            got,
            [
                self.pd / "SPMReport" / "accounts.dat",
                self.state / "SPMReport" / "accounts.dat",
            ][::-1],
        )
        self.assertEqual(auth.STORE_NAME, "accounts.dat")

    def test_unset_folders_are_skipped_and_the_order_is_state_dir_programdata_localappdata(
        self,
    ):
        local = tmp()
        with (
            mock.patch.object(auth, "USERS_PATH", tmp() / "users.json"),
            mock.patch.dict(os.environ, {"LOCALAPPDATA": str(local)}),
        ):
            self.assertEqual(
                [m.parent.parent for m in auth._mirrors(auth.USERS_PATH)],
                [self.state, self.pd, local],
            )
            os.environ["ProgramData"] = ""
            self.assertEqual(
                [m.parent.parent for m in auth._mirrors(auth.USERS_PATH)],
                [self.state, local],
            )


class Storage(Isolated):
    def setUp(self):
        super().setUp()
        self.app = tmp()
        self.addCleanup(shutil.rmtree, self.app, True)
        p = mock.patch.object(auth, "USERS_PATH", self.app / "users.json")
        p.start()
        self.addCleanup(p.stop)

    def test_the_file_holds_only_a_sealed_text_and_the_same_goes_to_each_copy(
        self,
    ):
        auth.save({"users": {"小王": {"role": "operator"}}})
        body = json.loads((self.app / "users.json").read_text("utf-8"))
        self.assertEqual(list(body), ["sealed"])
        self.assertNotIn("小王", (self.app / "users.json").read_text("utf-8"))
        for m in auth._mirrors(auth.USERS_PATH):
            self.assertEqual(list(json.loads(m.read_text("utf-8"))), ["sealed"])
        self.assertEqual(auth.load(), {"users": {"小王": {"role": "operator"}}})

    def test_non_ascii_names_are_stored_as_they_are_before_sealing(self):
        auth.save({"users": {"小王": {"role": "operator"}}})
        sealed = json.loads((self.app / "users.json").read_text("utf-8"))[
            "sealed"
        ]
        from spm_report import secret

        self.assertIn("小王", secret.unprotect(sealed, self.app))

    def test_a_copy_that_cannot_be_written_does_not_stop_the_save(self):
        blocker = self.state / "SPMReport"
        blocker.write_text("a file where a folder should be")
        auth.save({"users": {"a": {"role": "admin"}}})
        self.assertEqual(auth.load()["users"]["a"]["role"], "admin")

    def test_nothing_saved_means_no_accounts(self):
        self.assertEqual(auth.load(), {"users": {}})

    def test_a_lost_or_damaged_accounts_file_is_replaced_by_the_copy(self):
        auth.save({"users": {"a": {"role": "admin"}}})
        (self.app / "users.json").unlink()
        self.assertEqual(auth.load()["users"]["a"]["role"], "admin")
        (self.app / "users.json").write_text("{not json", "utf-8")
        self.assertEqual(auth.load()["users"]["a"]["role"], "admin")
        (self.app / "users.json").write_text(
            json.dumps({"sealed": "dev:AAAA"}), "utf-8"
        )
        self.assertEqual(auth.load()["users"]["a"]["role"], "admin")

    def test_a_sealed_text_without_a_users_table_is_not_accepted(self):
        from spm_report import secret

        for body in ('{"users": []}', '{"nothing": 1}', "[]"):
            with self.subTest(body=body):
                f = self.app / "x.json"
                f.write_text(
                    json.dumps({"sealed": secret.protect(body, self.app)}),
                    "utf-8",
                )
                self.assertIsNone(auth._open(f))
        self.assertIsNone(auth._open(self.app / "missing.json"))

    def test_an_old_plain_file_is_accepted_once_when_nothing_was_ever_sealed(
        self,
    ):
        (self.app / "users.json").write_text(
            json.dumps({"users": {"old": {"role": "operator"}}}), "utf-8"
        )
        self.assertEqual(auth.load()["users"], {"old": {"role": "operator"}})

    def test_a_plain_file_is_ignored_once_a_copy_exists(self):
        auth.save({"users": {"real": {"role": "operator"}}})
        (self.app / "users.json").write_text(
            json.dumps({"users": {"real": {"role": "admin"}}}), "utf-8"
        )
        self.assertEqual(auth.load()["users"]["real"]["role"], "operator")

    def test_a_plain_file_without_users_or_with_garbage_means_no_accounts(self):
        (self.app / "users.json").write_text(json.dumps({"users": []}), "utf-8")
        self.assertEqual(auth.load(), {"users": {}})
        (self.app / "users.json").write_text("garbage", "utf-8")
        self.assertEqual(auth.load(), {"users": {}})

    def test_an_explicit_path_is_used_and_has_no_copies(self):
        p = self.app / "other.json"
        auth.save({"users": {"z": {"role": "admin"}}}, p)
        self.assertTrue(p.exists())
        self.assertFalse((self.app / "users.json").exists())
        self.assertFalse((self.state / "SPMReport").exists())
        self.assertEqual(auth.load(p)["users"]["z"]["role"], "admin")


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
        auth.set_password("a", "pw-new-123", path=self.p)
        self.assertEqual(auth.verify("a", "pw-new-123", self.p), "admin")
        self.assertIsNone(auth.verify("a", "pw-aaaaaa", self.p))
        self.assertEqual(auth.load(self.p)["users"]["a"]["trial_days"], 3)
        auth.set_password("a", "pw-new-123", role="operator", path=self.p)
        self.assertEqual(auth.verify("a", "pw-new-123", self.p), "operator")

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
                        "hash": auth._hash("pw-old-1", salt, 1000),
                        "iterations": 1000,
                    },
                    "older": {
                        "role": "admin",
                        "salt": salt.hex(),
                        "hash": auth._hash("pw-old-2", salt),
                    },
                }
            },
            self.p,
        )
        self.assertEqual(auth.verify("old", "pw-old-1", self.p), "operator")
        self.assertEqual(auth.verify("older", "pw-old-2", self.p), "admin")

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
        self.assertTrue(auth.setup_admin("abcdef", self.p))
        self.assertEqual(auth.verify("admin", "abcdef", self.p), "admin")
        self.assertEqual((self.p.parent / ".installed").read_text("utf-8"), "1")
        self.assertEqual(auth.INSTALLED_MARK, ".installed")
        self.assertFalse(auth.needs_setup(self.p))

    def test_the_password_must_have_six_characters_and_nothing_is_made_otherwise(
        self,
    ):
        with self.assertRaisesRegex(ValueError, "^密码至少 6 位$"):
            auth.setup_admin("12345", self.p)
        self.assertEqual(auth.load(self.p), {"users": {}})
        self.assertFalse((self.p.parent / ".installed").exists())
        self.assertTrue(auth.setup_admin("123456", self.p))

    def test_a_second_setup_changes_nothing(self):
        auth.setup_admin("abcdef", self.p)
        self.assertFalse(auth.setup_admin("zzzzzz", self.p))
        self.assertEqual(auth.verify("admin", "abcdef", self.p), "admin")
        self.assertIsNone(auth.verify("admin", "zzzzzz", self.p))

    def test_deleting_the_accounts_file_does_not_make_a_new_setup_possible(
        self,
    ):
        auth.setup_admin("abcdef", self.p)
        self.p.unlink()
        self.assertFalse(auth.needs_setup(self.p))
        self.assertFalse(auth.setup_admin("hacker", self.p))

    def test_any_account_means_no_setup_even_without_the_mark(self):
        auth.set_password("a", "pw-aaaaaa", path=self.p)
        self.assertFalse(auth.needs_setup(self.p))

    def test_init_makes_an_admin_with_a_random_password_once(self):
        pw = auth.init_admin(self.p)
        self.assertRegex(pw, r"^[A-Za-z0-9_-]{8}$")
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
        auth.add_trial("t", "pw-trial-1", 3, self.p)

    def access(self, now, first=False):
        return auth.check_access("t", now, self.p, first)

    def user(self):
        return auth.load(self.p)["users"]["t"]

    def test_a_trial_is_an_operator_with_days_and_no_start_yet(self):
        u = self.user()
        self.assertEqual((u["role"], u["trial_days"]), ("operator", 3))
        self.assertNotIn("first_login", u)
        self.assertEqual(auth.verify("t", "pw-trial-1", self.p), "operator")

    def test_the_days_are_a_whole_number_and_adding_again_starts_over(self):
        auth.add_trial("t", "pw-trial-1", "5", self.p)
        self.assertEqual(self.user()["trial_days"], 5)
        self.assertEqual(self.access(self.NOW, first=True), "")
        self.assertIn("first_login", self.user())
        auth.add_trial("t", "pw-trial-1", 2, self.p)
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
        auth.set_password("full", "pw-full-12", path=self.p)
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


class ResetCertificate(Isolated):
    def setUp(self):
        super().setUp()
        self.key = Ed25519PrivateKey.generate()
        self.pub = pub_of(self.key)
        self.p = tmp() / "users.json"
        auth.set_password("boss", "pw-boss-123", role="admin", path=self.p)
        auth.set_password("op", "pw-op-1234", role="operator", path=self.p)

    def raw(self, **kw):
        return json.dumps(issue(self.key, reset=True, **kw)).encode()

    def reset(self, raw, password="new-pass-1"):  # noqa: S107
        return auth.reset_with_certificate(raw, password, self.p, A, self.pub)

    def test_a_valid_certificate_sets_the_admin_password_and_returns_the_account_name(
        self,
    ):
        self.assertEqual(self.reset(self.raw()), "boss")
        self.assertEqual(auth.verify("boss", "new-pass-1", self.p), "admin")
        self.assertIsNone(auth.verify("boss", "pw-boss-123", self.p))
        self.assertEqual(auth.verify("op", "pw-op-1234", self.p), "operator")
        self.assertEqual(auth.load(self.p)["reset_used"], ["S0001"])

    def test_a_certificate_works_once(self):
        raw = self.raw()
        self.reset(raw)
        with self.assertRaisesRegex(
            ValueError, "^该重设证书已使用，请联系供应商重新获取$"
        ):
            self.reset(raw, "another-pw-1")
        self.assertEqual(auth.verify("boss", "new-pass-1", self.p), "admin")
        self.reset(self.raw(serial="S0002"), "third-pass-1")
        self.assertEqual(auth.load(self.p)["reset_used"], ["S0001", "S0002"])

    def test_a_short_password_is_refused_and_the_certificate_stays_unused(self):
        with self.assertRaisesRegex(ValueError, "^密码至少 6 位$"):
            self.reset(self.raw(), "12345")
        self.assertNotIn("reset_used", auth.load(self.p))
        self.assertEqual(auth.verify("boss", "pw-boss-123", self.p), "admin")
        self.assertEqual(self.reset(self.raw(), "123456"), "boss")

    def test_without_an_admin_account_it_says_so(self):
        auth.delete("boss", self.p)
        with self.assertRaisesRegex(
            ValueError,
            "^无法读取管理员账号，请使用安装本软件时的 Windows 用户登录后重试$",
        ):
            self.reset(self.raw())

    def test_the_first_admin_in_the_list_is_the_one_reset(self):
        auth.set_password("boss2", "pw-boss2-1", role="admin", path=self.p)
        auth.set_password("op0", "pw-op0-123", role="operator", path=self.p)
        self.assertEqual(self.reset(self.raw()), "boss")

    def test_certificate_checks_come_first(self):
        with self.assertRaisesRegex(ValueError, "证书无效"):
            auth.reset_with_certificate(
                b"junk", "new-pass-1", self.p, A, self.pub
            )
        self.assertEqual(auth.verify("boss", "pw-boss-123", self.p), "admin")


class CommandLine(unittest.TestCase):
    def run_main(self, argv, **patches):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            auth.main(argv)
        return out.getvalue().strip()

    def test_init_prints_the_new_password_once_or_says_there_are_accounts(self):
        with mock.patch.object(auth, "init_admin", return_value="Pw123456"):
            self.assertEqual(
                self.run_main(["init"]),
                "已建管理员 admin，初始密码：Pw123456（只在这里显示一次）",
            )
        with mock.patch.object(auth, "init_admin", return_value=None):
            self.assertEqual(self.run_main(["init"]), "已有账号，没有新建")
        with mock.patch.object(auth, "init_admin", return_value="Pw123456"):
            self.assertEqual(
                self.run_main(["init", "extra"]),
                "已建管理员 admin，初始密码：Pw123456（只在这里显示一次）",
            )

    def test_passwd_asks_for_the_password_and_sets_it(self):
        with (
            mock.patch.object(auth, "set_password") as sp,
            mock.patch.object(
                auth.getpass, "getpass", return_value="secret-1"
            ) as gp,
        ):
            self.assertEqual(self.run_main(["passwd", "小王"]), "已改")
        sp.assert_called_once_with("小王", "secret-1")
        gp.assert_called_once_with("新密码：")

    def test_trial_makes_a_trial_account_of_the_given_days(self):
        with (
            mock.patch.object(auth, "add_trial") as at,
            mock.patch.object(
                auth.getpass, "getpass", return_value="secret-2"
            ) as gp,
        ):
            self.assertEqual(
                self.run_main(["trial", "试用1", "3"]),
                "已建试用账号 试用1，3 天，从第一次登录开始算",
            )
        at.assert_called_once_with("试用1", "secret-2", 3)
        gp.assert_called_once_with("试用账号的密码：")

    def test_anything_else_prints_the_help_text(self):
        for argv in (
            [],
            ["passwd"],
            ["passwd", "a", "b"],
            ["trial", "a"],
            ["trial", "a", "1", "2"],
            ["whatever"],
        ):
            with (
                self.subTest(argv=argv),
                mock.patch.object(auth, "set_password") as sp,
                mock.patch.object(auth, "add_trial") as at,
                mock.patch.object(auth, "init_admin") as ia,
            ):
                self.assertEqual(self.run_main(argv), auth.__doc__.strip())
                sp.assert_not_called()
                at.assert_not_called()
                ia.assert_not_called()

    def test_the_arguments_default_to_the_process_arguments(self):
        with (
            mock.patch.object(sys, "argv", ["auth", "init"]),
            mock.patch.object(auth, "init_admin", return_value=None),
        ):
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                auth.main()
        self.assertEqual(out.getvalue().strip(), "已有账号，没有新建")


class MachineCode(unittest.TestCase):
    def test_groups_of_four_upper_case_joined_by_dashes(self):
        self.assertEqual(
            lic._fmt("abcdef0123456789zzzz"), "ABCD-EF01-2345-6789"
        )
        self.assertEqual(lic._fmt("abcdef0123456789", 2), "ABCD-EF01")

    def test_the_code_is_hashed_from_the_hardware_id_and_cached_for_the_run(
        self,
    ):
        with (
            mock.patch.object(lic, "_CODE", None),
            mock.patch.object(
                lic, "_raw_machine_id", return_value="hw-1"
            ) as raw,
        ):
            code = lic.machine_code()
            self.assertEqual(
                code, lic._fmt(hashlib.sha256(b"SPM-v1|hw-1").hexdigest())
            )
            self.assertRegex(code, r"^[0-9A-F]{4}(-[0-9A-F]{4}){3}$")
            self.assertEqual(lic.machine_code(), code)
            raw.assert_called_once()
        with (
            mock.patch.object(lic, "_CODE", None),
            mock.patch.object(lic, "_raw_machine_id", return_value="hw-2"),
        ):
            self.assertNotEqual(lic.machine_code(), code)

    def test_on_a_mac_it_is_the_hardware_uuid_in_lower_case(self):
        out = types.SimpleNamespace(
            stdout='  | "IOPlatformUUID" = "ABCDEF01-2345-6789-ABCD-EF0123456789"\n'
        )
        with (
            mock.patch.object(sys, "platform", "darwin"),
            mock.patch.object(lic.subprocess, "run", return_value=out) as run,
        ):
            self.assertEqual(
                lic._raw_machine_id(), "abcdef01-2345-6789-abcd-ef0123456789"
            )
        self.assertEqual(
            run.call_args.args[0],
            ["ioreg", "-rd1", "-c", "IOPlatformExpertDevice"],
        )
        self.assertEqual(run.call_args.kwargs["timeout"], 10)

    def test_on_a_mac_without_a_uuid_or_with_a_failing_tool_there_is_no_id(
        self,
    ):
        # ticket 31: no shared "unknown" id any more; an empty id means no machine code
        with mock.patch.object(sys, "platform", "darwin"):
            with mock.patch.object(
                lic.subprocess,
                "run",
                return_value=types.SimpleNamespace(stdout="nothing"),
            ):
                self.assertEqual(lic._raw_machine_id(), "")
            with mock.patch.object(lic.subprocess, "run", side_effect=OSError):
                self.assertEqual(lic._raw_machine_id(), "")
            with mock.patch.object(
                lic.subprocess,
                "run",
                return_value=types.SimpleNamespace(
                    stdout='"IOPlatformUUID" = "short"'
                ),
            ):
                self.assertEqual(lic._raw_machine_id(), "")

    def test_on_linux_the_first_readable_machine_id_file_wins(self):
        seen = []

        def read(self, *a, **k):
            seen.append(str(self))
            if str(self) == "/etc/machine-id":
                raise OSError
            return "  dbus-id-1\n"

        with (
            mock.patch.object(sys, "platform", "linux"),
            mock.patch.object(Path, "read_text", read),
        ):
            self.assertEqual(lic._raw_machine_id(), "dbus-id-1")
        self.assertEqual(seen, ["/etc/machine-id", "/var/lib/dbus/machine-id"])
        with (
            mock.patch.object(sys, "platform", "linux"),
            mock.patch.object(
                Path, "read_text", lambda self, *a, **k: "first\n"
            ),
        ):
            self.assertEqual(lic._raw_machine_id(), "first")

    def test_on_linux_without_any_id_file_the_network_address_is_used(self):
        with (
            mock.patch.object(sys, "platform", "linux"),
            mock.patch.object(Path, "read_text", side_effect=OSError),
            mock.patch("uuid.getnode", return_value=123456789),
        ):
            self.assertEqual(lic._raw_machine_id(), "123456789")

    def fake_winreg(self, guid="ABCD-GUID", fail=False):
        mod = types.ModuleType("winreg")
        mod.HKEY_LOCAL_MACHINE, mod.KEY_READ, mod.KEY_WOW64_64KEY = (
            "HKLM",
            1,
            256,
        )
        mod.calls = []

        def open_key(root, sub, res, access):
            mod.calls.append((root, sub, res, access))
            if fail:
                raise OSError
            return "key"

        mod.OpenKey = open_key
        mod.QueryValueEx = lambda k, name: (guid, 1)
        return mod

    def test_on_windows_the_machine_guid_and_the_board_uuid_are_both_used_in_lower_case(
        self,
    ):
        reg = self.fake_winreg("ABCD-GUID")
        out = types.SimpleNamespace(
            stdout="  AAAAAAAA-BBBB-CCCC-DDDD-EEEEEEEEEEEE \n"
        )
        with (
            mock.patch.object(sys, "platform", "win32"),
            mock.patch.dict(sys.modules, {"winreg": reg}),
            mock.patch.object(lic.subprocess, "run", return_value=out) as run,
        ):
            self.assertEqual(
                lic._raw_machine_id(),
                "abcd-guid|aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee",
            )
        self.assertEqual(
            reg.calls,
            [("HKLM", r"SOFTWARE\Microsoft\Cryptography", 0, 1 | 256)],
        )
        args = run.call_args.args[0]
        self.assertEqual(args[:3], ["powershell", "-NoProfile", "-Command"])
        self.assertIn("Win32_ComputerSystemProduct", args[3])
        self.assertEqual(
            (
                run.call_args.kwargs["timeout"],
                run.call_args.kwargs["creationflags"],
            ),
            (20, 0x08000000),
        )

    def test_a_board_uuid_that_is_all_zero_or_all_f_or_malformed_is_left_out(
        self,
    ):
        for text in (
            "00000000-0000-0000-0000-000000000000",
            "FFFFFFFF-FFFF-FFFF-FFFF-FFFFFFFFFFFF",
            "not a uuid",
            "",
            "ABC",
            "AAAAAAAA-BBBB-CCCC-DDDD-EEEEEEEEEEEE-1",
        ):
            with (
                self.subTest(text=text),
                mock.patch.object(sys, "platform", "win32"),
                mock.patch.dict(
                    sys.modules, {"winreg": self.fake_winreg("g1")}
                ),
                mock.patch.object(
                    lic.subprocess,
                    "run",
                    return_value=types.SimpleNamespace(stdout=text),
                ),
            ):
                self.assertEqual(lic._raw_machine_id(), "g1")

    def test_a_32_hex_board_uuid_without_dashes_is_accepted(self):
        with (
            mock.patch.object(sys, "platform", "win32"),
            mock.patch.dict(
                sys.modules, {"winreg": self.fake_winreg(fail=True)}
            ),
            mock.patch.object(
                lic.subprocess,
                "run",
                return_value=types.SimpleNamespace(stdout="a" * 32),
            ),
        ):
            self.assertEqual(lic._raw_machine_id(), "a" * 32)

    def test_on_windows_when_both_fail_there_is_no_id(self):
        with (
            mock.patch.object(sys, "platform", "win32"),
            mock.patch.dict(
                sys.modules, {"winreg": self.fake_winreg(fail=True)}
            ),
            mock.patch.object(lic.subprocess, "run", side_effect=OSError),
        ):
            self.assertEqual(lic._raw_machine_id(), "")


class Signing(unittest.TestCase):
    def test_the_signed_text_is_the_five_fields_sorted_and_compact(self):
        data = {
            "customer": "某某公司",
            "machine": A,
            "issued": "2026-01-01",
            "expires": "2027-01-01",
            "serial": "S1",
            "signature": "x",
            "extra": 1,
        }
        self.assertEqual(
            lic.payload_bytes(data).decode("utf-8"),
            '{"customer":"某某公司","expires":"2027-01-01","issued":"2026-01-01","machine":"%s","serial":"S1"}'
            % A,
        )

    def test_missing_fields_are_written_as_null_and_the_reset_flag_only_when_true(
        self,
    ):
        self.assertEqual(
            lic.payload_bytes({}).decode(),
            '{"customer":null,"expires":null,"issued":null,"machine":null,"serial":null}',
        )
        self.assertNotIn(
            "reset_admin", lic.payload_bytes({"reset_admin": False}).decode()
        )
        self.assertNotIn(
            "reset_admin", lic.payload_bytes({"reset_admin": 0}).decode()
        )
        self.assertEqual(
            lic.payload_bytes({"reset_admin": True}).decode(),
            '{"customer":null,"expires":null,"issued":null,"machine":null,"reset_admin":true,"serial":null}',
        )

    def test_a_signature_is_good_only_for_the_same_text_and_the_same_key(self):
        key = Ed25519PrivateKey.generate()
        sig = base64.b64encode(key.sign(b"hello")).decode()
        self.assertTrue(lic._verify(sig, b"hello", pub_of(key)))
        self.assertFalse(lic._verify(sig, b"hellO", pub_of(key)))
        self.assertFalse(
            lic._verify(sig, b"hello", pub_of(Ed25519PrivateKey.generate()))
        )
        self.assertFalse(lic._verify("%%%not-base64", b"hello", pub_of(key)))
        self.assertFalse(lic._verify("", b"hello", pub_of(key)))
        self.assertFalse(
            lic._verify(sig, b"hello", base64.b64encode(b"short").decode())
        )

    def test_without_a_key_given_the_one_built_into_the_program_decides(self):
        key = Ed25519PrivateKey.generate()
        sig = base64.b64encode(key.sign(b"hello")).decode()
        self.assertFalse(lic._verify(sig, b"hello", None))
        self.assertFalse(lic._verify(sig, b"hello", ""))
        self.assertEqual(len(base64.b64decode(lic.PUBLIC_KEY_B64)), 32)


class LastSeenState(Isolated):
    def setUp(self):
        super().setUp()
        self.folder = tmp()
        self.addCleanup(shutil.rmtree, self.folder, True)

    def test_the_two_places_are_the_program_folder_and_programdata(self):
        self.assertEqual(
            lic._state_paths(self.folder),
            [
                self.folder / "license_state.json",
                self.pd / "SPMReport" / "license_state.json",
            ],
        )
        os.environ.pop("ProgramData")
        self.assertEqual(
            lic._state_paths(self.folder), [self.folder / "license_state.json"]
        )

    def test_the_check_value_depends_on_machine_and_date(self):
        m = lic._mac(A, "2026-01-01")
        self.assertRegex(m, r"^[0-9a-f]{64}$")
        self.assertEqual(m, lic._mac(A, "2026-01-01"))
        self.assertNotEqual(m, lic._mac(B, "2026-01-01"))
        self.assertNotEqual(m, lic._mac(A, "2026-01-02"))

    def test_what_is_written_is_read_back_from_either_place(self):
        lic._write_state(self.folder, A, "2026-03-04")
        self.assertEqual(lic._read_state(self.folder, A), "2026-03-04")
        (self.folder / "license_state.json").unlink()
        self.assertEqual(lic._read_state(self.folder, A), "2026-03-04")
        self.assertEqual(lic._read_state(self.folder, B), "")

    def test_the_latest_good_date_wins_and_edited_or_broken_records_are_ignored(
        self,
    ):
        lic._write_state(self.folder, A, "2026-03-04")
        pd_file = self.pd / "SPMReport" / "license_state.json"
        pd_file.write_text(
            json.dumps({"last_seen": "2026-09-09", "mac": "forged"}), "utf-8"
        )
        self.assertEqual(lic._read_state(self.folder, A), "2026-03-04")
        pd_file.write_text(
            json.dumps(
                {"last_seen": "2026-05-05", "mac": lic._mac(A, "2026-05-05")}
            ),
            "utf-8",
        )
        self.assertEqual(lic._read_state(self.folder, A), "2026-05-05")
        (self.folder / "license_state.json").write_text("garbage", "utf-8")
        pd_file.write_text("{}", "utf-8")
        self.assertEqual(lic._read_state(self.folder, A), "")

    def test_a_missing_folder_does_not_stop_the_write_and_missing_parents_are_made(
        self,
    ):
        lic._write_state(self.folder / "not" / "there", A, "2026-01-01")
        self.assertTrue((self.pd / "SPMReport" / "license_state.json").exists())
        body = json.loads(
            (self.pd / "SPMReport" / "license_state.json").read_text("utf-8")
        )
        self.assertEqual(
            body, {"last_seen": "2026-01-01", "mac": lic._mac(A, "2026-01-01")}
        )

    def test_the_machine_code_note_is_written_with_a_line_end_and_a_missing_folder_is_ignored(
        self,
    ):
        lic._write_code_file(self.folder, "请发给供应商")
        self.assertEqual(
            (self.folder / "机器码.txt").read_bytes().decode("utf-8"),
            "请发给供应商\n",
        )
        lic._write_code_file(self.folder / "gone", "x")

    def test_off_windows_the_registry_is_not_used(self):
        self.assertIsNone(lic._reg_read())
        self.assertIsNone(lic._reg_write("x"))

    def fake_reg(self, value="v", fail=False):
        mod = types.ModuleType("winreg")
        mod.HKEY_CURRENT_USER, mod.REG_SZ = "HKCU", 1
        mod.calls = []

        def open_key(root, sub):
            mod.calls.append(("open", root, sub))
            if fail:
                raise OSError
            return "k"

        mod.OpenKey = open_key
        mod.QueryValueEx = lambda k, name: (
            (value, 1) if name == "state" else (_ for _ in ()).throw(OSError())
        )

        def create(root, sub):
            mod.calls.append(("create", root, sub))
            if fail:
                raise OSError
            return "k2"

        mod.CreateKey = create
        mod.SetValueEx = lambda k, name, res, typ, text: mod.calls.append(
            ("set", k, name, res, typ, text)
        )
        return mod

    def test_on_windows_the_registry_gets_a_third_copy(self):
        reg = self.fake_reg("stored-text")
        with (
            mock.patch.object(sys, "platform", "win32"),
            mock.patch.dict(sys.modules, {"winreg": reg}),
        ):
            self.assertEqual(lic._reg_read(), "stored-text")
            lic._reg_write("new-text")
        self.assertEqual(
            reg.calls,
            [
                ("open", "HKCU", r"Software\SPMReport"),
                ("create", "HKCU", r"Software\SPMReport"),
                ("set", "k2", "state", 0, 1, "new-text"),
            ],
        )

    def test_on_windows_a_registry_error_is_swallowed(self):
        reg = self.fake_reg(fail=True)
        with (
            mock.patch.object(sys, "platform", "win32"),
            mock.patch.dict(sys.modules, {"winreg": reg}),
        ):
            self.assertIsNone(lic._reg_read())
            self.assertIsNone(lic._reg_write("x"))

    def test_the_registry_copy_counts_when_reading_and_is_written_with_the_files(
        self,
    ):
        body = json.dumps(
            {"last_seen": "2026-12-12", "mac": lic._mac(A, "2026-12-12")}
        )
        reg = self.fake_reg(body)
        with (
            mock.patch.object(sys, "platform", "win32"),
            mock.patch.dict(sys.modules, {"winreg": reg}),
        ):
            self.assertEqual(lic._read_state(self.folder, A), "2026-12-12")
            lic._write_state(self.folder, A, "2026-01-01")
        self.assertIn(
            (
                "set",
                "k2",
                "state",
                0,
                1,
                json.dumps(
                    {
                        "last_seen": "2026-01-01",
                        "mac": lic._mac(A, "2026-01-01"),
                    }
                ),
            ),
            reg.calls,
        )


class Checking(Isolated):
    def setUp(self):
        super().setUp()
        self.key = Ed25519PrivateKey.generate()
        self.pub = pub_of(self.key)
        self.dir = tmp()
        self.addCleanup(shutil.rmtree, self.dir, True)

    def put(self, data, bom=False):
        raw = json.dumps(data, ensure_ascii=False).encode("utf-8")
        (self.dir / lic.LICENSE_NAME).write_bytes(
            (b"\xef\xbb\xbf" if bom else b"") + raw
        )

    def chk(self, today=datetime.date(2026, 6, 1), machine=A):
        return lic.check(
            self.dir, today=today, public_key_b64=self.pub, machine=machine
        )

    def test_no_certificate_says_so_with_the_code_and_leaves_a_note_with_the_code(
        self,
    ):
        ok, why = self.chk()
        self.assertFalse(ok)
        self.assertEqual(
            why, "未找到安装证书。请将以下机器码发送给供应商：" + A
        )
        self.assertEqual(
            (self.dir / "机器码.txt").read_text("utf-8"), why + "\n"
        )
        self.assertFalse((self.dir / "license_state.json").exists())

    def test_a_good_certificate_with_and_without_an_end_date(self):
        self.put(issue(self.key))
        self.assertEqual(self.chk(), (True, "安装证书有效：某某公司，长期有效"))
        self.put(issue(self.key, expires="2027-01-01"))
        self.assertEqual(
            self.chk(), (True, "安装证书有效：某某公司，到期日 2027-01-01")
        )

    def test_a_certificate_with_a_bom_from_notepad_is_read(self):
        self.put(issue(self.key), bom=True)
        self.assertTrue(self.chk()[0])

    def test_the_last_day_still_works_and_the_day_after_does_not(self):
        self.put(issue(self.key, expires="2026-06-01"))
        self.assertTrue(self.chk(datetime.date(2026, 6, 1))[0])
        ok, why = self.chk(datetime.date(2026, 6, 2))
        self.assertEqual(
            (ok, why),
            (False, "安装证书已过期（到期日 2026-06-01），请联系供应商续期"),
        )

    def test_turning_the_clock_back_does_not_bring_an_expired_certificate_back(
        self,
    ):
        self.put(issue(self.key, expires="2026-06-01"))
        self.assertFalse(self.chk(datetime.date(2026, 7, 1))[0])
        self.assertFalse(self.chk(datetime.date(2026, 5, 1))[0])
        self.assertEqual(lic._read_state(self.dir, A), "2026-07-01")

    def test_the_latest_date_seen_is_remembered_and_the_earlier_one_never_replaces_it(
        self,
    ):
        self.put(issue(self.key))
        self.chk(datetime.date(2026, 7, 1))
        self.chk(datetime.date(2026, 6, 1))
        self.assertEqual(lic._read_state(self.dir, A), "2026-07-01")
        self.chk(datetime.date(2026, 8, 1))
        self.assertEqual(lic._read_state(self.dir, A), "2026-08-01")

    def test_a_certificate_for_another_computer_shows_this_computers_code_and_remembers_nothing(
        self,
    ):
        self.put(issue(self.key, machine=B))
        ok, why = self.chk()
        self.assertEqual(
            (ok, why),
            (False, "该证书与本机不匹配，请联系供应商\n这台电脑的机器码：" + A),
        )
        self.assertEqual(
            (self.dir / "机器码.txt").read_text("utf-8"), lic.M_NO + A + "\n"
        )
        self.assertFalse((self.dir / "license_state.json").exists())

    def test_a_changed_or_foreign_certificate_is_invalid_and_remembers_nothing(
        self,
    ):
        d = issue(self.key)
        d["customer"] = "别人"
        self.put(d)
        self.assertEqual(
            self.chk(), (False, "安装证书无效（文件已被修改），请联系供应商")
        )
        self.put(issue(Ed25519PrivateKey.generate()))
        self.assertEqual(self.chk()[1], lic.M_BAD)
        (self.dir / lic.LICENSE_NAME).write_text("not json", "utf-8")
        self.assertEqual(self.chk()[1], lic.M_BAD)
        d = issue(self.key)
        del d["signature"]
        self.put(d)
        self.assertEqual(self.chk()[1], lic.M_BAD)
        self.assertFalse((self.dir / "license_state.json").exists())

    def test_the_serial_must_be_text_or_empty(self):
        self.put(issue(self.key, serial=None))
        self.assertTrue(self.chk()[0])
        self.put(issue(self.key, serial=12345))
        self.assertEqual(self.chk(), (False, lic.M_BAD))

    def test_an_end_date_that_is_not_a_real_date_is_refused_with_its_text(self):
        for bad in (
            "2028-00-00",
            "2028-13-01",
            "2028-1-1",
            "20280101",
            "2028/01/01",
            "2028-01-011",
            2028,
        ):
            with self.subTest(bad=bad):
                self.put(issue(self.key, expires=bad))
                ok, why = self.chk()
                self.assertEqual(
                    (ok, why),
                    (False, f"证书到期日 {bad} 无效，请联系供应商重新签发"),
                )

    def test_the_checks_use_the_program_folder_when_none_is_given(self):
        with mock.patch.object(lic, "ROOT", self.dir):
            self.put(issue(self.key))
            self.assertTrue(
                lic.check(
                    today=datetime.date(2026, 6, 1),
                    public_key_b64=self.pub,
                    machine=A,
                )[0]
            )

    def test_the_machine_and_the_date_default_to_this_computer_and_today(self):
        with mock.patch.object(lic, "machine_code", return_value=A):
            self.put(
                issue(
                    self.key,
                    expires=(
                        datetime.date.today() + datetime.timedelta(days=5)
                    ).isoformat(),
                )
            )
            self.assertTrue(lic.check(self.dir, public_key_b64=self.pub)[0])
            self.put(
                issue(
                    self.key,
                    expires=(
                        datetime.date.today() - datetime.timedelta(days=1)
                    ).isoformat(),
                )
            )
            self.assertFalse(lic.check(self.dir, public_key_b64=self.pub)[0])


class Importing(Isolated):
    def setUp(self):
        super().setUp()
        self.key = Ed25519PrivateKey.generate()
        self.pub = pub_of(self.key)
        self.dir = tmp()
        self.src = tmp()
        for d in (self.dir, self.src):
            self.addCleanup(shutil.rmtree, d, True)

    def file(self, data, name="new.lic"):
        p = self.src / name
        p.write_bytes(json.dumps(data, ensure_ascii=False).encode("utf-8"))
        return p

    def imp(self, path):
        return lic.import_license(path, self.dir, self.pub, A)

    def test_a_usable_certificate_is_installed_and_the_message_asks_for_a_restart(
        self,
    ):
        data = issue(self.key)
        self.assertEqual(
            self.imp(self.file(data)), (True, "证书已导入，请重新启动软件")
        )
        self.assertEqual(
            json.loads((self.dir / "license.lic").read_text("utf-8")), data
        )
        self.assertEqual(
            sorted(p.name for p in self.dir.iterdir()), ["license.lic"]
        )

    def test_a_missing_file_is_reported(self):
        self.assertEqual(
            self.imp(self.src / "nope.lic"),
            (False, "无法读取该文件，请重新选择"),
        )
        self.assertEqual(
            self.imp(str(self.src)), (False, "无法读取该文件，请重新选择")
        )

    def test_a_bad_certificate_leaves_the_old_one_alone_and_says_why(self):
        old = self.file(issue(self.key, serial="OLD1"), "old.lic")
        self.imp(old)
        before = (self.dir / "license.lic").read_bytes()
        bad = issue(self.key, serial="NEW1")
        bad["customer"] = "改过"
        self.assertEqual(self.imp(self.file(bad)), (False, lic.M_BAD))
        other = self.imp(self.file(issue(self.key, machine=B, serial="NEW2")))
        self.assertEqual(
            other,
            (False, "该证书与本机不匹配，请联系供应商\n这台电脑的机器码：" + A),
        )
        expired = self.imp(
            self.file(issue(self.key, expires="2020-01-01", serial="NEW3"))
        )
        self.assertEqual(
            expired,
            (False, "安装证书已过期（到期日 2020-01-01），请联系供应商续期"),
        )
        self.assertEqual((self.dir / "license.lic").read_bytes(), before)
        self.assertEqual(
            sorted(p.name for p in self.dir.iterdir()), ["license.lic"]
        )

    def test_the_reset_certificate_is_not_an_installation_certificate(self):
        ok, why = self.imp(self.file(issue(self.key, reset=True)))
        self.assertEqual(
            (ok, why),
            (False, "此文件为重设管理员证书，请在登录页点击「忘记密码」导入"),
        )
        self.assertFalse((self.dir / "license.lic").exists())

    def test_the_old_certificate_is_kept_under_its_serial_when_a_different_one_replaces_it(
        self,
    ):
        first = self.file(issue(self.key, serial="OLD1"), "a.lic")
        second = self.file(issue(self.key, serial="NEW1"), "b.lic")
        self.imp(first)
        self.imp(second)
        self.assertEqual(
            json.loads((self.dir / "license.lic").read_text("utf-8"))["serial"],
            "NEW1",
        )
        self.assertEqual(
            (self.dir / "license_旧_OLD1.lic").read_bytes(), first.read_bytes()
        )

    def test_importing_the_same_file_again_makes_no_backup(self):
        f = self.file(issue(self.key, serial="OLD1"))
        self.imp(f)
        self.imp(f)
        self.assertEqual(
            sorted(p.name for p in self.dir.iterdir()), ["license.lic"]
        )

    def test_an_old_file_that_cannot_be_read_or_has_no_serial_is_kept_as_unknown(
        self,
    ):
        (self.dir / "license.lic").write_bytes(b"\xff\xfenot json")
        self.imp(self.file(issue(self.key, serial="NEW1")))
        self.assertEqual(
            (self.dir / "license_旧_未知.lic").read_bytes(), b"\xff\xfenot json"
        )
        (self.dir / "license.lic").write_text(
            json.dumps({"customer": "x"}), "utf-8"
        )
        self.imp(self.file(issue(self.key, serial="NEW2")))
        self.assertEqual(
            json.loads((self.dir / "license_旧_未知.lic").read_text("utf-8")),
            {"customer": "x"},
        )

    def test_when_the_folder_cannot_be_written_the_old_certificate_stays_and_the_copy_by_hand_is_explained(
        self,
    ):
        self.imp(self.file(issue(self.key, serial="OLD1"), "a.lic"))
        before = (self.dir / "license.lic").read_bytes()
        with mock.patch.object(
            lic.os, "replace", side_effect=OSError("denied")
        ):
            ok, why = self.imp(
                self.file(issue(self.key, serial="NEW1"), "b.lic")
            )
        self.assertFalse(ok)
        self.assertEqual(
            why,
            "无法将证书写入安装目录（权限不足）。请手动将证书文件复制到："
            + str(self.dir),
        )
        self.assertEqual((self.dir / "license.lic").read_bytes(), before)
        self.assertFalse((self.dir / "license.lic.new").exists())

    def test_the_program_folder_and_this_computer_are_the_defaults(self):
        with (
            mock.patch.object(lic, "ROOT", self.dir),
            mock.patch.object(lic, "machine_code", return_value=A),
        ):
            self.assertTrue(
                lic.import_license(
                    self.file(issue(self.key)), public_key_b64=self.pub
                )[0]
            )
        self.assertTrue((self.dir / "license.lic").exists())


class PopupText(unittest.TestCase):
    def test_the_machine_code_is_split_off_on_its_own(self):
        self.assertEqual(
            lic._popup_lines(
                "未找到安装证书。请将以下机器码发送给供应商：" + A
            ),
            ("未找到安装证书。请将以下机器码发送给供应商：", A),
        )
        self.assertEqual(
            lic._popup_lines(
                "该证书与本机不匹配\n这台电脑的机器码：" + B + "  "
            ),
            ("该证书与本机不匹配\n这台电脑的机器码：", B),
        )

    def test_the_last_code_is_taken_and_the_sentence_loses_trailing_space_only(
        self,
    ):
        self.assertEqual(lic._popup_lines(f"旧 {A} 新 {B}"), (f"旧 {A} 新", B))
        self.assertEqual(
            lic._popup_lines("码 AAAA-1111-BBBB"), ("码", "AAAA-1111-BBBB")
        )
        self.assertEqual(
            lic._popup_lines(" 前面有空格 " + A), (" 前面有空格", A)
        )

    def test_text_without_a_code_stays_whole(self):
        self.assertEqual(
            lic._popup_lines("无法读取该文件，请重新选择"),
            ("无法读取该文件，请重新选择", ""),
        )
        self.assertEqual(
            lic._popup_lines("aaaa-1111-bbbb"), ("aaaa-1111-bbbb", "")
        )
        self.assertEqual(lic._popup_lines("AAAA-1111"), ("AAAA-1111", ""))
        self.assertEqual(lic._popup_lines(""), ("", ""))


class FakeTk:
    class Var:
        def __init__(self, root=None, value=""):
            self.root, self.v = root, value

        def set(self, v):
            self.v = v

        def get(self):
            return self.v

    class Widget:
        def __init__(self, parent=None, **kw):
            self.parent, self.kw, self.packed = parent, kw, None

        def pack(self, **kw):
            self.packed = kw

    class Root:
        def __init__(self):
            self.log, self.clip = [], []

        def title(self, t):
            self.log.append(("title", t))

        def resizable(self, a, b):
            self.log.append(("resizable", a, b))

        def iconbitmap(self, p):
            self.log.append(("icon", p))
            if self.icon_fail:
                raise RuntimeError

        icon_fail = False

        def clipboard_clear(self):
            self.clip = []
            self.log.append("clear")

        def clipboard_append(self, t):
            self.clip.append(t)

        def update(self):
            self.log.append("update")

        def destroy(self):
            self.log.append("destroy")

    def __init__(self):
        mod = types.ModuleType("tkinter")
        outer = self
        outer.widgets = []

        def widget(kind):
            class W(FakeTk.Widget):
                def __init__(self, parent=None, **kw):
                    super().__init__(parent, **kw)
                    self.kind = kind
                    outer.widgets.append(self)

            return W

        mod.StringVar, mod.Label, mod.Frame, mod.Button = (
            FakeTk.Var,
            widget("label"),
            widget("frame"),
            widget("button"),
        )
        mod.filedialog = types.SimpleNamespace(
            askopenfilename=lambda **kw: outer.picked
        )
        outer.picked = ""
        self.module = mod

    def buttons(self):
        return {w.kw["text"]: w for w in self.widgets if w.kind == "button"}


class PopupWindow(unittest.TestCase):
    def build(self, why, **root_attrs):
        fake = FakeTk()
        root = FakeTk.Root()
        for k, v in root_attrs.items():
            setattr(root, k, v)
        with mock.patch.dict(sys.modules, {"tkinter": fake.module}):
            ui = lic._build_popup(root, why)
        return fake, root, ui

    def test_the_window_has_a_title_is_fixed_in_size_and_shows_the_sentence_and_the_code_apart(
        self,
    ):
        fake, root, ui = self.build(lic.M_NO + A)
        self.assertIn(("title", "振动测量报告 · 安装证书"), root.log)
        self.assertIn(("resizable", False, False), root.log)
        self.assertEqual((ui["msg"].get(), ui["code"].get()), (lic.M_NO, A))
        self.assertEqual(ui["buttons"], ["复制", "导入证书", "关闭"])
        self.assertEqual(
            [w.kw["width"] for w in fake.buttons().values()], [10, 10, 10]
        )
        labels = [w for w in fake.widgets if w.kind == "label"]
        self.assertEqual(labels[0].kw["wraplength"], 460)
        self.assertEqual(labels[1].kw["fg"], "#bb2227")
        self.assertEqual(labels[0].packed, {"pady": (16, 4)})
        self.assertEqual(labels[1].packed, {"pady": (0, 10)})

    def test_the_sentence_and_the_code_are_shown_in_the_window_itself_the_buttons_side_by_side_in_a_row(
        self,
    ):
        fake, root, ui = self.build(lic.M_NO + A)
        self.assertIs(ui["msg"].root, root)
        self.assertIs(ui["code"].root, root)
        sentence, code = [w for w in fake.widgets if w.kind == "label"]
        self.assertIs(sentence.parent, root)
        self.assertIs(code.parent, root)
        self.assertIs(sentence.kw["textvariable"], ui["msg"])
        self.assertIs(code.kw["textvariable"], ui["code"])
        self.assertEqual(sentence.kw["justify"], "left")
        self.assertEqual(sentence.kw["padx"], 20)
        self.assertEqual(sentence.kw["font"][0], "Microsoft YaHei")
        self.assertEqual(code.kw["font"][0], "Consolas")
        self.assertGreater(code.kw["font"][1], sentence.kw["font"][1])
        self.assertEqual(code.kw["font"][2], "bold")
        (row,) = [w for w in fake.widgets if w.kind == "frame"]
        self.assertIs(row.parent, root)
        self.assertEqual(row.packed, {"pady": (0, 14)})
        for button in fake.buttons().values():
            self.assertIs(button.parent, row)
            self.assertEqual(button.packed, {"side": "left", "padx": 6})

    def test_copy_puts_the_code_on_the_clipboard_or_the_whole_text_when_there_is_no_code(
        self,
    ):
        fake, root, ui = self.build(lic.M_NO + A)
        fake.buttons()["复制"].kw["command"]()
        self.assertEqual(root.clip, [A])
        self.assertEqual(root.log[-1], "update")
        fake, root, ui = self.build("无法读取该文件")
        fake.buttons()["复制"].kw["command"]()
        self.assertEqual(root.clip, ["无法读取该文件"])

    def test_close_closes_the_window(self):
        fake, root, ui = self.build("x")
        fake.buttons()["关闭"].kw["command"]()
        self.assertEqual(root.log[-1], "destroy")

    def test_a_good_import_closes_the_window_and_tells_the_caller_to_carry_on(
        self,
    ):
        fake, root, ui = self.build("x")
        with mock.patch.object(
            lic, "import_license", return_value=(True, lic.M_IMPORTED)
        ) as imp:
            ui["import_path"](Path("/some/new.lic"))
        imp.assert_called_once_with(Path("/some/new.lic"))
        self.assertTrue(ui["state"]["imported"])
        self.assertEqual(root.log[-1], "destroy")

    def test_a_refused_import_shows_the_reason_with_the_code_apart_and_keeps_the_window(
        self,
    ):
        fake, root, ui = self.build("x")
        with mock.patch.object(
            lic,
            "import_license",
            return_value=(False, lic.M_OTHER + "\n这台电脑的机器码：" + A),
        ):
            ui["import_path"](Path("/some/bad.lic"))
        self.assertFalse(ui["state"]["imported"])
        self.assertNotIn("destroy", root.log)
        self.assertEqual(
            (ui["msg"].get(), ui["code"].get()),
            (lic.M_OTHER + "\n这台电脑的机器码：", A),
        )

    def test_the_import_button_asks_for_a_lic_file_and_a_cancel_changes_nothing(
        self,
    ):
        fake, root, ui = self.build("x")
        seen = {}
        fake.module.filedialog.askopenfilename = lambda **kw: (
            seen.update(kw),
            fake.picked,
        )[1]
        with (
            mock.patch.object(lic, "import_license") as imp,
            mock.patch.dict(sys.modules, {"tkinter": fake.module}),
        ):
            fake.buttons()["导入证书"].kw["command"]()
            imp.assert_not_called()
            fake.picked = "/some/new.lic"
            imp.return_value = (True, "ok")
            fake.buttons()["导入证书"].kw["command"]()
            imp.assert_called_once_with(Path("/some/new.lic"))
        self.assertEqual(seen["title"], "选供应商发来的安装证书")
        self.assertEqual(
            seen["filetypes"], [("安装证书", "*.lic"), ("所有文件", "*.*")]
        )
        self.assertIs(seen["parent"], root)

    def test_our_own_icon_is_used_when_the_program_folder_has_one_and_a_broken_icon_does_not_stop_the_window(
        self,
    ):
        folder = tmp()
        (folder / "spm.ico").write_bytes(b"ico")
        with mock.patch.object(config, "ROOT", folder):
            fake, root, ui = self.build("x")
        self.assertIn(("icon", str(folder / "spm.ico")), root.log)
        with mock.patch.object(config, "ROOT", folder):
            fake, root, ui = self.build("x", icon_fail=True)
        self.assertEqual(ui["buttons"], ["复制", "导入证书", "关闭"])
        with mock.patch.object(config, "ROOT", tmp()):
            fake, root, ui = self.build("x")
        self.assertFalse(
            [e for e in root.log if isinstance(e, tuple) and e[0] == "icon"]
        )


class Notify(unittest.TestCase):
    def test_the_automatic_tests_switch_the_window_off(self):
        fake = types.ModuleType("tkinter")
        fake.Tk = mock.Mock(side_effect=AssertionError("a window was opened"))
        with (
            mock.patch.dict(os.environ, {"SPM_NO_GUI": "1"}),
            mock.patch.dict(sys.modules, {"tkinter": fake}),
        ):
            self.assertIs(lic.notify("x"), False)
        fake.Tk.assert_not_called()
        for other in ("0", "", "true", "yes"):
            root = mock.Mock()
            fake.Tk = mock.Mock(return_value=root)
            with (
                self.subTest(value=other),
                mock.patch.dict(os.environ, {"SPM_NO_GUI": other}),
                mock.patch.dict(sys.modules, {"tkinter": fake}),
                mock.patch.object(
                    lic,
                    "_build_popup",
                    return_value={"state": {"imported": True}},
                ),
            ):
                self.assertIs(lic.notify("x", tmp()), True)
            fake.Tk.assert_called_once_with()

    def test_the_window_is_built_in_the_new_root_with_the_reason(self):
        root = mock.Mock()
        fake = types.ModuleType("tkinter")
        fake.Tk = mock.Mock(return_value=root)
        with (
            mock.patch.dict(os.environ, {"SPM_NO_GUI": "0"}),
            mock.patch.dict(sys.modules, {"tkinter": fake}),
            mock.patch.object(
                lic, "_build_popup", return_value={"state": {"imported": False}}
            ) as bp,
        ):
            lic.notify("缺证书 " + A, tmp())
        bp.assert_called_once_with(root, "缺证书 " + A)

    def test_when_the_window_cannot_open_the_reason_is_written_down_printed_and_the_console_waits(
        self,
    ):
        folder = tmp()
        out = io.StringIO()
        fake = types.ModuleType("tkinter")
        fake.Tk = mock.Mock(side_effect=RuntimeError("no display"))
        with (
            mock.patch.dict(os.environ, {"SPM_NO_GUI": "0"}),
            mock.patch.dict(sys.modules, {"tkinter": fake}),
            mock.patch("builtins.input") as inp,
            contextlib.redirect_stdout(out),
        ):
            self.assertIs(lic.notify("原因 " + A, folder), False)
        text = (
            "无法打开安装证书窗口：RuntimeError: no display\n原因 " + A + "\n"
        )
        self.assertEqual((folder / "弹窗错误.txt").read_text("utf-8"), text)
        self.assertEqual(out.getvalue(), text + "\n")
        inp.assert_called_once_with("请将上方机器码发送给供应商，按回车键关闭")

    def test_a_failure_while_building_the_window_closes_the_half_made_window_first(
        self,
    ):
        folder = tmp()
        root = mock.Mock()
        fake = types.ModuleType("tkinter")
        fake.Tk = mock.Mock(return_value=root)
        with (
            mock.patch.dict(os.environ, {"SPM_NO_GUI": "0"}),
            mock.patch.dict(sys.modules, {"tkinter": fake}),
            mock.patch.object(
                lic, "_build_popup", side_effect=ValueError("bad")
            ),
            mock.patch("builtins.input"),
            contextlib.redirect_stdout(io.StringIO()),
        ):
            lic.notify("x", folder)
        root.destroy.assert_called_once()
        self.assertIn(
            "ValueError: bad", (folder / "弹窗错误.txt").read_text("utf-8")
        )

    def test_after_the_window_closes_the_caller_learns_whether_a_certificate_was_imported(
        self,
    ):
        for imported in (True, False):
            root = mock.Mock()
            fake = types.ModuleType("tkinter")
            fake.Tk = mock.Mock(return_value=root)
            with (
                self.subTest(imported=imported),
                mock.patch.dict(os.environ, {"SPM_NO_GUI": "0"}),
                mock.patch.dict(sys.modules, {"tkinter": fake}),
                mock.patch.object(
                    lic,
                    "_build_popup",
                    return_value={"state": {"imported": imported}},
                ),
            ):
                self.assertEqual(lic.notify("x", tmp()), imported)
            root.mainloop.assert_called_once()


class ResetCheck(Isolated):
    def setUp(self):
        super().setUp()
        self.key = Ed25519PrivateKey.generate()
        self.pub = pub_of(self.key)

    def raw(self, **kw):
        return json.dumps(issue(self.key, **kw)).encode()

    def test_a_signed_reset_certificate_for_this_computer_is_returned(self):
        got = lic.check_reset(self.raw(reset=True), A, self.pub)
        self.assertEqual(
            (got["serial"], got["machine"], got["reset_admin"]),
            ("S0001", A, True),
        )

    def test_a_bom_is_tolerated(self):
        self.assertTrue(
            lic.check_reset(
                b"\xef\xbb\xbf" + self.raw(reset=True), A, self.pub
            )["reset_admin"]
        )

    def test_changed_unsigned_or_foreign_files_are_all_invalid(self):
        msg = "证书无效（已被修改或非供应商签发）"
        edited = issue(self.key, reset=True)
        edited["serial"] = "S9999"
        for raw in (
            b"junk",
            json.dumps(edited).encode(),
            json.dumps({"x": 1}).encode(),
            json.dumps(
                issue(Ed25519PrivateKey.generate(), reset=True)
            ).encode(),
        ):
            with (
                self.subTest(raw=raw[:20]),
                self.assertRaises(ValueError) as cm,
            ):
                lic.check_reset(raw, A, self.pub)
            self.assertEqual(str(cm.exception), msg)

    def test_another_computer_and_a_plain_certificate_are_refused_with_their_own_words(
        self,
    ):
        with self.assertRaisesRegex(
            ValueError, "^该证书与本机不匹配，请将机器码发送给供应商重新签发$"
        ):
            lic.check_reset(self.raw(reset=True, machine=B), A, self.pub)
        with self.assertRaisesRegex(
            ValueError, "^该文件不是重设证书，请联系供应商重新签发$"
        ):
            lic.check_reset(self.raw(), A, self.pub)

    def test_this_computers_code_is_the_default(self):
        with mock.patch.object(lic, "machine_code", return_value=A):
            self.assertTrue(
                lic.check_reset(self.raw(reset=True), None, self.pub)[
                    "reset_admin"
                ]
            )
        with (
            mock.patch.object(lic, "machine_code", return_value=B),
            self.assertRaises(ValueError),
        ):
            lic.check_reset(self.raw(reset=True), None, self.pub)


if __name__ == "__main__":
    unittest.main()
