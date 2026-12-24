"""The forgotten-password page after a refusal (ticket 82, Jalane's PR 46 comment): a
certificate that cannot reset (expired, used, not for this PC) leaves nothing to type,
so the page shows only why, the machine code to send for a new one, and 返回登录.
A password mistake keeps the form: it can be fixed on the spot."""

import base64
import datetime
import json
import sys
import unittest
from pathlib import Path
from unittest import mock

from cryptography.hazmat.primitives import serialization as s
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from spm_report import license as lic
from tests.test_password_checklist import ChecklistPage

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import make_license as ml

M = "AAAA-BBBB-CCCC-DDDD"


class CertificatePage(ChecklistPage):
    def setUp(self):
        super().setUp()
        self.key = Ed25519PrivateKey.generate()
        pub = base64.b64encode(
            self.key.public_key().public_bytes(
                s.Encoding.Raw, s.PublicFormat.Raw
            )
        ).decode()
        for name, value in (
            ("PUBLIC_KEY_B64", pub),
            ("machine_code", lambda: M),
        ):
            p = mock.patch.object(lic, name, value)
            p.start()
            self.addCleanup(p.stop)

    def certificate(self, expires=None):
        cert = self.d / "重设管理员.lic"
        cert.write_text(
            json.dumps(
                ml.issue(self.key, "现场", M, expires=expires, reset_admin=True)
            ),
            "utf-8",
        )
        return cert

    def filled(self, cert, password, confirm=None):
        page = self.open("/forgot")
        page.set_input_files("input[name=cert]", str(cert))
        page.fill("input[name=new]", password)
        page.fill("input[name=confirm]", confirm or password)
        return page

    def send(self, expires, password, confirm=None):
        page = self.filled(self.certificate(expires), password, confirm)
        page.click("form button", force=True)
        page.wait_for_load_state()
        return page

    def test_an_expired_certificate_leaves_only_why_and_the_machine_code(self):
        ended = (
            datetime.date.today() - datetime.timedelta(days=30)
        ).isoformat()
        page = self.send(ended, "Factory-2026")
        text = page.inner_text("body")
        self.assertIn("该重设证书已过期，请联系供应商重新签发", text)
        self.assertIn(M, text)
        self.assertIn("返回登录", text)
        for gone in ("input[name=cert]", "input[name=new]", ".pwr"):
            self.assertEqual(page.locator(gone).count(), 0, gone)
        self.assertNotIn(
            "以获取", text
        )  # the reason already says: ask the supplier

    def test_two_passwords_that_differ_keep_the_form_to_fix_it(self):
        page = self.send(None, "Factory-2026", confirm="Factory-2027")
        self.assertIn("两次输入的密码不一致", page.inner_text("body"))
        self.assertEqual(page.locator("input[name=new]").count(), 1)


class PressedTwice(CertificatePage):
    """Ticket 98: → pressed twice 40 ms apart reset the password, then the page said the
    certificate was used, and the Admin asked the supplier for a new one for nothing."""

    def test_pressing_the_arrow_twice_shows_that_the_password_was_reset(self):
        page = self.filled(self.certificate(), "Factory-2026")
        page.evaluate(
            """() => {
              const go = document.querySelector('form button');
              go.click();
              setTimeout(() => go.click(), 40);
            }"""
        )
        page.wait_for_timeout(500)  # both presses are in, and their replies
        page.wait_for_selector(".okmsg, .err")
        text = page.inner_text("body")
        self.assertIn("密码已重设，请使用 admin 和新密码登录", text)
        self.assertNotIn("该重设证书已使用", text)

    def test_a_certificate_used_earlier_is_still_refused(self):
        cert = self.certificate()
        first = self.filled(cert, "Factory-2026")
        first.click("form button")
        first.wait_for_load_state()
        self.assertIn("密码已重设", first.inner_text("body"))
        again = self.filled(cert, "Factory-2027")
        again.click("form button")
        again.wait_for_load_state()
        self.assertIn(
            "该重设证书已使用，请联系供应商重新获取", again.inner_text("body")
        )


if __name__ == "__main__":
    unittest.main()
