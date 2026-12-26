"""A new password works at once for an account that was waiting after wrong passwords
(ticket 97). The wait belongs to the password it was counted against: the Admin setting
a new password, or a reset certificate, ends it; wrong guesses at the new password are
limited the same way."""

import datetime
import http.client
import json
import unittest
from unittest import mock

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from spm_report import license as lic
from spm_report import login_guard, web
from tests.access_support import A, issue, pub_of
from tests.live_app import PASSWORD, LiveApp

T0 = datetime.datetime(2026, 12, 23, 9, 0)
LOCKED = "密码错误次数过多，请 5 分钟后再试。"
NEW = "Brand-new-pw1"


class NewPasswordEndsTheWait(LiveApp):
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

    def lock(self, who):
        for i in range(login_guard.LIMIT):
            self.guess(who, f"wrong{i}")
        self.assertIn(LOCKED, self.guess(who, PASSWORD).text)

    def test_a_new_password_from_the_admin_works_at_once(self):
        self.lock("op")
        got = self.req(
            "POST",
            "/admin/save",
            {"name": "op", "new": NEW, "confirm_pw": PASSWORD},
            who="admin",
        )
        self.assertIn("op：密码已保存", got.text)
        got = self.guess("op", NEW)
        self.assertEqual(got.status, 200)
        self.assertNotIn(LOCKED, got.text)

    def test_wrong_guesses_at_the_new_password_still_make_the_account_wait(
        self,
    ):
        self.lock("op")
        self.req(
            "POST",
            "/admin/save",
            {"name": "op", "new": NEW, "confirm_pw": PASSWORD},
            who="admin",
        )
        for i in range(login_guard.LIMIT):
            self.assertEqual(self.guess("op", f"again{i}").status, 401)
        got = self.guess("op", NEW)
        self.assertEqual(got.status, 429)
        self.assertIn(LOCKED, got.text)

    def test_a_certificate_reset_makes_the_new_admin_password_work_at_once(
        self,
    ):
        key = Ed25519PrivateKey.generate()
        for name, value in (
            ("PUBLIC_KEY_B64", pub_of(key)),
            ("machine_code", lambda: A),
        ):
            p = mock.patch.object(lic, name, value)
            p.start()
            self.addCleanup(p.stop)
        self.lock("admin")
        got = self.post_forgot(json.dumps(issue(key, reset=True)).encode())
        self.assertIn("密码已重设，请使用 admin 和新密码登录", got)
        got = self.guess("admin", NEW)
        self.assertEqual(got.status, 200)
        self.assertNotIn(LOCKED, got.text)

    def post_forgot(self, cert: bytes) -> str:
        """The forgotten-password form as the browser sends it: the certificate file
        and the new password twice."""
        boundary = "----spmtest"
        parts = [
            f'--{boundary}\r\nContent-Disposition: form-data; name="{n}"'
            f"\r\n\r\n{NEW}\r\n".encode()
            for n in ("new", "confirm")
        ]
        parts.append(
            f'--{boundary}\r\nContent-Disposition: form-data; name="cert"; '
            f'filename="reset.lic"\r\nContent-Type: application/octet-stream'
            f"\r\n\r\n".encode()
            + cert
            + f"\r\n--{boundary}--\r\n".encode()
        )
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=60)
        c.request(
            "POST",
            "/forgot",
            b"".join(parts),
            {"Content-Type": f"multipart/form-data; boundary={boundary}"},
        )
        return c.getresponse().read().decode("utf-8")


if __name__ == "__main__":
    unittest.main()
