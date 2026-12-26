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


class CertificateForm(ChecklistPage):
    """The reset form with a signed certificate; no tests, so each page below runs only
    its own."""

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

    def send(self, expires, password, confirm=None, cert=None):
        page = self.filled(cert or self.certificate(expires), password, confirm)
        page.click("form button", force=True)
        page.wait_for_load_state()
        return page

    def can_sign_in(self, who, password):
        return bool(
            self.req(
                "POST", "/login", {"user": who, "password": password}
            ).cookie
        )

    def press_arrow_twice(self, page, apart_ms=40):
        """Two real mouse presses on →: Playwright's dblclick sends only one POST."""
        box = page.locator("form button").bounding_box()
        x, y = box["x"] + box["width"] / 2, box["y"] + box["height"] / 2
        page.mouse.click(x, y)
        page.wait_for_timeout(apart_ms)
        page.mouse.click(x, y)
        page.wait_for_selector(".okmsg, .err")
        page.wait_for_load_state("networkidle")
        return page


class CertificatePage(CertificateForm):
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


class PressedTwice(CertificateForm):
    """Issue #98: → pressed twice, 40 ms apart, reset the password and then showed the
    refusal of the second press. The server's refusal of a used certificate stays."""

    def test_pressing_the_arrow_twice_quickly_shows_the_password_was_reset(
        self,
    ):
        page = self.press_arrow_twice(
            self.filled(self.certificate(), "Factory-2026")
        )
        text = page.inner_text("body")
        self.assertIn("密码已重设，请使用 admin 和新密码登录", text)
        self.assertNotIn("该重设证书已使用", text)
        self.assertTrue(self.can_sign_in("admin", "Factory-2026"))

    def test_pressing_enter_twice_quickly_shows_the_password_was_reset(self):
        page = self.filled(self.certificate(), "Factory-2026")
        page.focus("input[name=confirm]")
        page.keyboard.press("Enter")
        page.wait_for_timeout(40)
        page.keyboard.press("Enter")
        page.wait_for_selector(".okmsg, .err")
        page.wait_for_load_state("networkidle")
        self.assertIn("密码已重设", page.inner_text("body"))

    def test_a_certificate_used_earlier_is_still_refused(self):
        cert = self.certificate()
        self.assertIn(
            "密码已重设",
            self.send(None, "Factory-2026", cert=cert).inner_text("body"),
        )
        page = self.send(None, "Factory-2027", cert=cert)
        self.assertIn(
            "该重设证书已使用，请联系供应商重新获取", page.inner_text("body")
        )
        self.assertTrue(self.can_sign_in("admin", "Factory-2026"))

    def test_coming_back_to_the_page_lets_the_form_be_sent_again(self):
        """Back from the reply, Chrome can show the page as it was left, button locked.
        Headless Chromium reloads instead, so the page stays (a listener after the
        page's own cancels the send) and is told it was restored, as the back/forward
        cache tells it."""
        page = self.filled(self.certificate(), "Factory-2026")
        page.evaluate(
            "document.querySelector('form')"
            ".addEventListener('submit', e => e.preventDefault())"
        )
        page.click("form button")
        self.assertTrue(page.locator("form button").is_disabled())
        page.evaluate(
            "dispatchEvent(new PageTransitionEvent('pageshow', {persisted: true}))"
        )
        self.assertTrue(page.locator("form button").is_enabled())
        page.fill("input[name=new]", "weak")
        self.assertTrue(page.locator("form button").is_disabled())  # checklist


if __name__ == "__main__":
    unittest.main()
