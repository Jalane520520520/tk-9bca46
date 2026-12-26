"""A new password ends the wait after wrong passwords (issue #97). The wait is for
guesses at the old password; once the Admin sets a new one, or a reset certificate
does, the new password works at once. Wrong passwords still make an account wait."""

import base64
import contextlib
import datetime
import http.client
import io
import json
import shutil
import sys
import unittest
import uuid
from pathlib import Path
from unittest import mock

from cryptography.hazmat.primitives import serialization as s
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from spm_report import auth, login_guard, web
from spm_report import license as lic
from tests.access_support import Isolated, tmp
from tests.live_app import PASSWORD, LiveApp

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import make_license as ml

T0 = datetime.datetime(2026, 12, 23, 9, 0)
M = "AAAA-BBBB-CCCC-DDDD"
NEW = "Brand-new-pw1"
LOCKED = "密码错误次数过多，请 5 分钟后再试。"


class NewPasswordEndsWait(LiveApp):
    accounts = LiveApp.accounts + (("op2", "operator"),)

    def setUp(self):
        self.now = T0
        self.key = Ed25519PrivateKey.generate()
        pub = base64.b64encode(
            self.key.public_key().public_bytes(
                s.Encoding.Raw, s.PublicFormat.Raw
            )
        ).decode()
        for target, name, value in (
            (web.Handler, "clock", staticmethod(lambda: self.now)),
            (lic, "PUBLIC_KEY_B64", pub),
            (lic, "machine_code", lambda: M),
        ):
            p = mock.patch.object(target, name, value)
            p.start()
            self.addCleanup(p.stop)
        super().setUp()

    def guess(self, who, password):
        return self.req("POST", "/login", {"user": who, "password": password})

    def make_wait(self, who):
        for i in range(login_guard.LIMIT):
            self.guess(who, f"wrong{i}")
        self.assertEqual(self.guess(who, PASSWORD).status, 429)

    def admin_sets(self, name, new):
        return self.req(
            "POST",
            "/admin/save",
            {"name": name, "new": new, "confirm_pw": PASSWORD},
            who="admin",
        )

    def reset_with_certificate(self, new):
        """POST /forgot as the page does: multipart, with the certificate file."""
        cert = json.dumps(ml.issue(self.key, "现场", M, reset_admin=True))
        sep = uuid.uuid4().hex
        parts = [
            f'--{sep}\r\nContent-Disposition: form-data; name="cert"; '
            f'filename="reset.lic"\r\n\r\n{cert}\r\n',
            f'--{sep}\r\nContent-Disposition: form-data; name="new"\r\n\r\n'
            f"{new}\r\n",
            f'--{sep}\r\nContent-Disposition: form-data; name="confirm"\r\n\r\n'
            f"{new}\r\n",
            f"--{sep}--\r\n",
        ]
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=60)
        c.request(
            "POST",
            "/forgot",
            "".join(parts).encode("utf-8"),
            {"Content-Type": f"multipart/form-data; boundary={sep}"},
        )
        r = c.getresponse()
        return r.status, r.read().decode("utf-8")

    def test_a_new_password_set_by_the_admin_works_at_once(self):
        self.make_wait("op")
        self.assertIn("op：密码已保存", self.admin_sets("op", NEW).text)
        got = self.guess("op", NEW)
        self.assertEqual(got.status, 200)
        self.assertNotEqual(got.cookie, "")

    def test_wrong_guesses_after_the_new_password_still_make_a_wait(self):
        self.make_wait("op")
        self.admin_sets("op", NEW)
        for i in range(login_guard.LIMIT):
            self.assertEqual(self.guess("op", f"wrong{i}").status, 401)
        got = self.guess("op", NEW)
        self.assertEqual(got.status, 429)
        self.assertIn(LOCKED, got.text)

    def test_saving_without_a_new_password_leaves_the_wait(self):
        self.make_wait("op")
        self.assertIn("没有改动", self.admin_sets("op", "").text)
        self.assertEqual(self.guess("op", PASSWORD).status, 429)

    def test_a_new_password_for_one_account_leaves_another_waiting(self):
        self.make_wait("op")
        self.make_wait("op2")
        self.admin_sets("op", NEW)
        self.assertEqual(self.guess("op", NEW).status, 200)
        self.assertEqual(self.guess("op2", PASSWORD).status, 429)

    def test_after_a_certificate_reset_the_new_admin_password_works_at_once(
        self,
    ):
        self.make_wait("admin")
        status, text = self.reset_with_certificate(NEW)
        self.assertEqual(status, 200)
        self.assertIn("密码已重设，请使用 admin 和新密码登录", text)
        self.assertEqual(self.guess("admin", NEW).status, 200)

    def test_a_refused_certificate_leaves_the_wait(self):
        self.make_wait("admin")
        self.key = Ed25519PrivateKey.generate()  # signed by someone else
        status, _ = self.reset_with_certificate(NEW)
        self.assertEqual(status, 403)
        self.assertEqual(self.guess("admin", PASSWORD).status, 429)

    def test_a_weak_password_on_the_reset_page_leaves_the_wait(self):
        self.make_wait("admin")
        status, _ = self.reset_with_certificate("weak")
        self.assertEqual(status, 400)
        self.assertEqual(self.guess("admin", PASSWORD).status, 429)


class CommandLinePasswdEndsWait(Isolated):
    """`python -m spm_report.auth passwd NAME` is the third way to a new password."""

    def setUp(self):
        super().setUp()
        folder = tmp()
        self.addCleanup(shutil.rmtree, folder, True)
        p = mock.patch.object(auth, "USERS_PATH", folder / "users.json")
        p.start()
        self.addCleanup(p.stop)
        auth.set_password("op", PASSWORD, role="operator")

    def test_a_new_password_set_at_the_command_line_works_at_once(self):
        for i in range(login_guard.LIMIT):
            with self.assertRaises(login_guard.WrongPassword):
                login_guard.verify("op", f"wrong{i}", T0)
        with self.assertRaises(login_guard.MustWait):
            login_guard.verify("op", PASSWORD, T0)
        with (
            mock.patch.object(auth.getpass, "getpass", return_value=NEW),
            contextlib.redirect_stdout(io.StringIO()),
        ):
            auth.main(["passwd", "op"])
        self.assertEqual(login_guard.verify("op", NEW, T0), "operator")


if __name__ == "__main__":
    unittest.main()
