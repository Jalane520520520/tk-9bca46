import contextlib
import io
import json
import os
import shutil
import sys
import unittest
from unittest import mock

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from spm_report import accounts_file, auth
from tests.access_support import A, Isolated, issue, pub_of, tmp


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
        self.assertEqual(list(body), ["sealed", "check"])
        self.assertNotIn("小王", (self.app / "users.json").read_text("utf-8"))
        for m in auth._mirrors(auth.USERS_PATH):
            self.assertEqual(
                list(json.loads(m.read_text("utf-8"))), ["sealed", "check"]
            )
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


class ResetCertificate(Isolated):
    def setUp(self):
        super().setUp()
        self.key = Ed25519PrivateKey.generate()
        self.pub = pub_of(self.key)
        self.p = tmp() / "users.json"
        auth.set_password("boss", "Pw-boss-123", role="admin", path=self.p)
        auth.set_password("op", "Pw-op-1234", role="operator", path=self.p)

    def raw(self, **kw):
        return json.dumps(issue(self.key, reset=True, **kw)).encode()

    def reset(self, raw, password="New-pass-1"):  # noqa: S107
        return auth.reset_with_certificate(raw, password, self.p, A, self.pub)

    def test_a_valid_certificate_sets_the_admin_password_and_returns_the_account_name(
        self,
    ):
        self.assertEqual(self.reset(self.raw()), "boss")
        self.assertEqual(auth.verify("boss", "New-pass-1", self.p), "admin")
        self.assertIsNone(auth.verify("boss", "Pw-boss-123", self.p))
        self.assertEqual(auth.verify("op", "Pw-op-1234", self.p), "operator")
        self.assertEqual(auth.load(self.p)["reset_used"], ["S0001"])

    def test_a_certificate_works_once(self):
        raw = self.raw()
        self.reset(raw)
        with self.assertRaisesRegex(
            ValueError, "^该重设证书已使用，请联系供应商重新获取$"
        ):
            self.reset(raw, "Another-pw-1")
        self.assertEqual(auth.verify("boss", "New-pass-1", self.p), "admin")
        self.reset(self.raw(serial="S0002"), "Third-pass-1")
        self.assertEqual(auth.load(self.p)["reset_used"], ["S0001", "S0002"])

    def test_a_short_password_is_refused_and_the_certificate_stays_unused(self):
        with self.assertRaisesRegex(ValueError, "^密码不符合要求：至少 8 位"):
            self.reset(self.raw(), "12345")
        self.assertNotIn("reset_used", auth.load(self.p))
        self.assertEqual(auth.verify("boss", "Pw-boss-123", self.p), "admin")
        self.assertEqual(self.reset(self.raw(), "Abc-12345"), "boss")

    def test_without_an_admin_account_it_says_so(self):
        auth.delete("boss", self.p)
        with self.assertRaisesRegex(
            ValueError,
            "^无法读取管理员账号，请使用安装本软件时的 Windows 用户登录后重试$",
        ):
            self.reset(self.raw())

    def test_the_one_admin_is_reset_because_a_second_admin_cannot_be_saved(
        self,
    ):
        # ticket 75: accounts have one Admin, so the reset has one to pick
        with self.assertRaises(accounts_file.NotAccounts):
            auth.set_password("boss2", "pw-boss2-1", role="admin", path=self.p)
        auth.set_password("op0", "pw-op0-123", role="operator", path=self.p)
        self.assertEqual(self.reset(self.raw()), "boss")

    def test_certificate_checks_come_first(self):
        with self.assertRaisesRegex(ValueError, "证书无效"):
            auth.reset_with_certificate(
                b"junk", "New-pass-1", self.p, A, self.pub
            )
        self.assertEqual(auth.verify("boss", "Pw-boss-123", self.p), "admin")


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
                auth.getpass, "getpass", return_value="Secret-1"
            ) as gp,
        ):
            self.assertEqual(self.run_main(["passwd", "小王"]), "已改")
        sp.assert_called_once_with("小王", "Secret-1")
        gp.assert_called_once_with("新密码：")

    def test_trial_makes_a_trial_account_of_the_given_days(self):
        with (
            mock.patch.object(auth, "add_trial") as at,
            mock.patch.object(
                auth.getpass, "getpass", return_value="Secret-2"
            ) as gp,
        ):
            self.assertEqual(
                self.run_main(["trial", "试用1", "3"]),
                "已建试用账号 试用1，3 天，从第一次登录开始算",
            )
        at.assert_called_once_with("试用1", "Secret-2", 3)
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


if __name__ == "__main__":
    unittest.main()
