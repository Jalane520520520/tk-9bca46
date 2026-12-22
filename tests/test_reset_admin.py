import datetime
import json
import os
import shutil
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tools")]
import base64  # noqa: E402

import license_tool  # noqa: E402
import make_license as ml  # noqa: E402
from cryptography.hazmat.primitives import serialization as s  # noqa: E402
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey  # noqa: E402

from spm_report import auth, clock  # noqa: E402
from spm_report import license as lic  # noqa: E402

M = "AAAA-BBBB-CCCC-DDDD"


class ResetAdmin(unittest.TestCase):
    def setUp(self):
        self.app = Path(tempfile.mkdtemp())
        self.state = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.app, True)
        self.addCleanup(shutil.rmtree, self.state, True)
        for p in (
            mock.patch.object(auth, "USERS_PATH", self.app / "users.json"),
            mock.patch.dict(os.environ, {"SPM_STATE_DIR": str(self.state)}),
        ):
            p.start()
            self.addCleanup(p.stop)
        auth.setup_admin("Old-123456")
        self.priv = Ed25519PrivateKey.generate()
        self.pub = base64.b64encode(
            self.priv.public_key().public_bytes(
                s.Encoding.Raw, s.PublicFormat.Raw
            )
        ).decode()

    def cert(self, machine=M, reset=True, expires=None):
        return json.dumps(
            ml.issue(
                self.priv, "现场", machine, expires=expires, reset_admin=reset
            )
        ).encode()

    def go(self, raw, new="New-123456"):
        return auth.reset_with_certificate(
            raw, new, machine=M, public_key_b64=self.pub
        )

    def test_reset_certificate_resets_and_new_password_logs_in(self):
        self.assertEqual(self.go(self.cert()), "admin")
        self.assertEqual(auth.verify("admin", "New-123456"), "admin")
        self.assertIsNone(auth.verify("admin", "Old-123456"))

    def test_a_weak_new_password_is_refused_and_the_certificate_stays_unused(
        self,
    ):  # issue #41: the classic rule
        with self.assertRaisesRegex(
            ValueError, "密码不符合要求：含大写字母、符号（如 \\? 或 !）"
        ):
            self.go(self.cert(), new="abc123456")
        self.assertEqual(self.go(self.cert(), new="Factory-2026"), "admin")

    def test_one_certificate_sent_twice_at_the_same_moment_resets_once(
        self,
    ):  # ticket 82 / issue #45, from the red team's test (verify run 50785950986)
        raw, real = self.cert(), auth.save
        both_checked = threading.Barrier(2, timeout=1)

        def save_once_both_have_checked(*a, **k):
            try:  # holds each request at the gap between "unused?" and "used"
                both_checked.wait()
            except threading.BrokenBarrierError:
                pass
            return real(*a, **k)

        results = []

        def use(new):
            try:
                results.append(("reset", self.go(raw, new)))
            except ValueError as e:
                results.append(("refused", str(e)))

        with mock.patch.object(auth, "save", save_once_both_have_checked):
            uses = [
                threading.Thread(target=use, args=(new,))
                for new in ("First-pass-1", "Second-pass-2")
            ]
            for t in uses:
                t.start()
            for t in uses:
                t.join()
        self.assertEqual(sorted(r[0] for r in results), ["refused", "reset"])

    def test_an_expired_certificate_is_refused(self):
        yesterday = (clock.today() - datetime.timedelta(days=1)).isoformat()
        with self.assertRaisesRegex(ValueError, "^该重设证书已过期"):
            self.go(self.cert(expires=yesterday))
        self.assertEqual(auth.verify("admin", "Old-123456"), "admin")

    def test_a_stop_while_saving_never_leaves_a_used_certificate_unmarked(self):
        raw, real, saves = self.cert(), auth.save, []

        def stop_on_second_save(*a, **k):  # the program stops after one write
            saves.append(1)
            if len(saves) > 1:
                raise OSError("the program was stopped")
            return real(*a, **k)

        with mock.patch.object(auth, "save", stop_on_second_save):
            try:
                self.go(raw)
            except OSError:
                pass
        if auth.verify("admin", "New-123456") == "admin":  # the reset happened
            with self.assertRaisesRegex(ValueError, "已使用"):
                self.go(raw, "Again-123456")

    def test_a_clock_set_back_does_not_bring_an_expired_certificate_back(self):
        ended = datetime.date(2026, 11, 21)
        real_day = datetime.date(
            2026, 12, 21
        )  # what the event log and files prove
        with (
            mock.patch.object(
                clock, "today", lambda: datetime.date(2026, 11, 1)
            ),
            mock.patch.object(
                lic.clock_floor, "known_floor", lambda _: real_day
            ),
        ):
            with self.assertRaisesRegex(ValueError, "^该重设证书已过期"):
                self.go(self.cert(expires=ended.isoformat()))

    def test_a_certificate_works_until_the_end_of_its_last_day(self):
        today = clock.today().isoformat()
        self.assertEqual(self.go(self.cert(expires=today)), "admin")

    def test_same_certificate_cannot_be_used_twice(self):
        raw = self.cert()
        self.go(raw)
        with self.assertRaisesRegex(ValueError, "已使用"):
            self.go(raw, "Third-123456")
        self.assertEqual(auth.verify("admin", "New-123456"), "admin")

    def test_other_computer_refused(self):
        with self.assertRaisesRegex(ValueError, "与本机不匹配"):
            self.go(self.cert("EEEE-BBBB-CCCC-DDDD"))

    def test_normal_licence_cannot_reset(self):
        with self.assertRaisesRegex(ValueError, "不是重设证书"):
            self.go(self.cert(reset=False))

    def test_tampered_certificate_refused(self):
        d = ml.issue(self.priv, "现场", M)
        d["reset_admin"] = True
        with self.assertRaisesRegex(ValueError, "已被修改"):
            self.go(json.dumps(d).encode())

    def test_short_password_refused(self):
        with self.assertRaisesRegex(ValueError, "至少 8 位"):
            self.go(self.cert(), "123")

    def test_reset_certificate_is_not_a_licence(self):
        src = self.app / "r.lic"
        src.write_bytes(self.cert())
        ok, why = lic.import_license(
            src, folder=self.app, public_key_b64=self.pub, machine=M
        )
        self.assertFalse(ok)
        self.assertIn("重设", why)
        self.assertFalse((self.app / lic.LICENSE_NAME).exists())

    def test_old_licences_still_verify(self):
        d = ml.issue(self.priv, "现场", M)
        self.assertNotIn("reset_admin", d)
        self.assertNotIn(b"reset_admin", ml.payload_bytes(d))

    def test_tool_issues_reset_certificate(self):
        key = self.app / "key.pem"
        ml.new_key(key)
        r = license_tool.do_issue(
            key, "现场", M, "", self.app / "o", self.app, reset_admin=True
        )
        self.assertTrue(r["ok"], r)
        self.assertEqual(Path(r["path"]).name, "重设管理员.lic")
        self.assertTrue(
            json.loads(Path(r["path"]).read_text("utf-8"))["reset_admin"]
        )

    def test_forgot_page_shows_machine_code_and_upload(self):
        from spm_report import web_login, web_routes

        body = web_login.forgot_page().decode()
        self.assertIn(lic.machine_code(), body)
        self.assertIn("type=file", body)
        self.assertIn(
            "选择供应商提供的证书", body
        )  # 自己的中文按钮：浏览器自带按钮随系统语言变英文
        self.assertIn(
            "placeholder=新密码 autocomplete", body
        )  # rules: the checklist
        route = web_routes.GET_ROUTES["/forgot"]
        self.assertEqual(route.handler, "_get_forgot")
        self.assertIs(route.access, web_routes.Access.SIGNED_OUT)

    def test_no_windows_admin_route_left(self):
        for w in ("reset_admin_cli", "is_windows_admin", "--reset-admin"):
            for f in [
                "spm_report/auth.py",
                *sorted(
                    p.relative_to(ROOT).as_posix()
                    for p in (ROOT / "spm_report").glob("web*.py")
                ),
            ]:
                self.assertNotIn(w, (ROOT / f).read_text("utf-8"), f)


if __name__ == "__main__":
    unittest.main()
