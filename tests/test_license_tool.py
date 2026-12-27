import ast
import datetime
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT))
import license_tool as lt  # noqa: E402
import make_license as ml  # noqa: E402

CODE = "ABCD-1234-EF56-7890"


class ToolTest(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp())
        self.key = self.d / "key.pem"

    def _issue(self, expires=""):
        return lt.do_issue(
            None, "客户", CODE, expires, self.d / "out", self.d / "led"
        )

    def test_key_added_while_open_is_found_on_next_click(self):
        with mock.patch.dict(os.environ, {"SPM_LICENSE_KEY": str(self.key)}):
            with self.assertRaises(ml.KeyMissing):
                self._issue()
            ml.new_key(self.key)
            self.assertTrue(self._issue()["ok"])

    def test_a_folder_that_refuses_permissions_still_gets_the_key(self):
        with mock.patch.object(Path, "chmod", side_effect=PermissionError):
            public = ml.new_key(self.key)
        self.assertEqual(ml.pub_b64(ml.load_key(self.key)), public)

    def test_gui_does_not_freeze_key_path_at_startup(self):
        tree = ast.parse(
            (ROOT / "tools" / "license_tool.py").read_text("utf-8")
        )
        gui = next(
            n
            for n in ast.walk(tree)
            if isinstance(n, ast.FunctionDef) and n.name == "gui"
        )
        names = [
            t.id
            for n in ast.walk(gui)
            if isinstance(n, ast.Assign)
            for t in n.targets
            if isinstance(t, ast.Name)
        ]
        self.assertNotIn("key", names)

    def test_impossible_date_rejected(self):
        r = lt.do_issue(
            None, "客户", CODE, "2026-10-90", self.d / "out", self.d / "led"
        )
        self.assertFalse(r["ok"])
        self.assertIn("到期日", r["msg"])
        self.assertFalse((self.d / "out" / "license.lic").exists())

    def test_past_date_rejected(self):
        y = (datetime.date.today() - datetime.timedelta(days=1)).isoformat()
        r = lt.do_issue(None, "客户", CODE, y, self.d / "out", self.d / "led")
        self.assertFalse(r["ok"])
        self.assertIn("已经过了", r["msg"])

    def test_valid_future_date_ok(self):
        with mock.patch.dict(os.environ, {"SPM_LICENSE_KEY": str(self.key)}):
            ml.new_key(self.key)
            self.assertTrue(self._issue("2099-12-31")["ok"])


if __name__ == "__main__":
    unittest.main()


class BadDateLicenseTest(unittest.TestCase):
    def setUp(self):
        import base64
        import json

        from cryptography.hazmat.primitives import serialization as s

        from spm_report import license as lic

        self.lic, self.m, self.w = (
            lic,
            "8B50-263B-6811-3347",
            Path(tempfile.mkdtemp()),
        )
        ml.new_key(self.w / "k.pem")
        k = ml.load_key(self.w / "k.pem")
        self.pub = base64.b64encode(
            k.public_key().public_bytes(s.Encoding.Raw, s.PublicFormat.Raw)
        ).decode()
        self.f = self.w / "in.lic"
        self.f.write_text(
            json.dumps(ml.issue(k, "J", self.m, "2028-00-00")), "utf-8"
        )

    def test_import_says_date_is_wrong(self):
        ok, why = self.lic.import_license(self.f, self.w, self.pub, self.m)
        self.assertFalse(ok)
        self.assertIn("到期日", why)
        self.assertFalse((self.w / "license.lic").exists())

    def test_start_says_date_is_wrong(self):
        (self.w / "license.lic").write_bytes(self.f.read_bytes())
        ok, why = self.lic.check(self.w, None, self.pub, self.m)
        self.assertFalse(ok)
        self.assertIn("到期日", why)


class EdgeSweepTest(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp())
        ml.new_key(self.d / "k.pem")
        env = {
            "SPM_LICENSE_KEY": str(self.d / "k.pem"),
            "SPM_ISSUED_DIR": str(self.d / "发证"),
        }
        p = mock.patch.dict(os.environ, env)
        p.start()
        self.addCleanup(p.stop)

    def _issue(self, c="客户", m=CODE, e=""):
        return lt.do_issue(None, c, m, e)

    def test_broken_key_says_chinese(self):
        for write in (
            lambda p: p.write_bytes(b""),
            lambda p: p.write_text("hello"),
            lambda p: p.mkdir(),
        ):
            p = Path(tempfile.mkdtemp()) / "key.pem"
            write(p)
            with mock.patch.dict(os.environ, {"SPM_LICENSE_KEY": str(p)}):
                with self.assertRaises(ml.KeyMissing) as c:
                    self._issue()
            self.assertIn("key.pem 打不开", str(c.exception))

    def test_customer_too_long_or_control_rejected(self):
        for name in ("x" * 300, "a\nb", "a\tb"):
            r = self._issue(c=name)
            self.assertFalse(r["ok"], name[:5])
            self.assertIn("客户名", r["msg"])
        self.assertFalse(list(self.d.rglob("license.lic")))

    def test_machine_found_inside_pasted_sentence(self):
        for said in (
            "没有安装证书。请把这串机器码发给供应商：",
            "未找到安装证书。请将以下机器码发送给供应商：",
        ):
            r = self._issue(m=said + CODE, c=said[:2])
            self.assertTrue(r["ok"], said)
            self.assertIn(
                f'"machine": "{CODE}"', Path(r["path"]).read_text("utf-8")
            )

    def test_date_spaces_are_trimmed(self):
        self.assertTrue(self._issue(e=" 2099-12-31\n")["ok"])

    def test_broken_ledger_stops_before_issuing(self):
        (self.d / "发证").mkdir()
        for bad in ("xx", "", "[]", "{}"):
            (self.d / "发证" / "台账.json").write_text(bad, "utf-8")
            r = self._issue()
            self.assertFalse(r["ok"], bad)
            self.assertIn("台账", r["msg"])
            self.assertEqual(
                (self.d / "发证" / "台账.json").read_text("utf-8"), bad
            )
        self.assertFalse(list(self.d.rglob("license.lic")))


class SignedWeirdFieldsTest(BadDateLicenseTest):
    def _signed(self, **kw):
        import base64
        import json

        k = ml.load_key(self.w / "k.pem")
        data = ml.issue(k, "J", self.m, None)
        data.update(kw)
        data["signature"] = base64.b64encode(
            k.sign(self.lic.payload_bytes(data))
        ).decode()
        return json.dumps(data).encode()

    def test_weird_fields_never_crash(self):
        for kw in (
            {"expires": 20271231},
            {"expires": ["x"]},
            {"expires": {"a": 1}},
            {"expires": "20271231"},
            {"expires": "2027-W01-1"},
            {"serial": ["x"]},
        ):
            self.f.write_bytes(self._signed(**kw))
            ok, _ = self.lic.import_license(self.f, self.w, self.pub, self.m)
            self.assertFalse(ok, kw)


class FormValuesTest(unittest.TestCase):
    def test_threshold_rejects_nan_and_infinity(self):
        from spm_report import ui_settings as u

        for t in ("nan", "inf", "-inf", "1e999", "abc"):
            self.assertIsNone(u.parse_number(t), t)
        self.assertEqual(u.parse_number("-5"), -5)

    def test_title_control_chars_removed(self):
        from spm_report import ui_settings as u

        self.assertEqual(u.clean_title("a\x01b\x0bc\n"), "abc")


class DateForms(unittest.TestCase):
    def test_common_date_forms(self):
        for raw in (
            "2029·12·12",
            "2029.12.12",
            "2029/12/12",
            "2029年12月12日",
            " 2029-12-12 ",
            "2029。12。12",
        ):
            self.assertEqual(lt._norm_date(raw), "2029-12-12", raw)
        self.assertEqual(lt._norm_date("2029-1-5"), "2029-01-05")
        for bad in ("明年", "20291212", "2029-13"):
            self.assertEqual(lt._norm_date(bad), bad)


class EdgeDates(unittest.TestCase):
    DATES = {
        "2028-00-00": ("不是真实日期", "无效"),
        "2028-02-30": ("不是真实日期", "无效"),
        "0001-01-01": ("已经过了", "已过期"),
        "9999-12-31": (None, None),
    }

    def setUp(self):
        import base64

        from cryptography.hazmat.primitives import serialization as s

        from spm_report import license as lic

        self.lic, self.m, self.d = (
            lic,
            "8B50-263B-6811-3347",
            Path(tempfile.mkdtemp()),
        )
        ml.new_key(self.d / "k.pem")
        self.k = ml.load_key(self.d / "k.pem")
        self.pub = base64.b64encode(
            self.k.public_key().public_bytes(s.Encoding.Raw, s.PublicFormat.Raw)
        ).decode()

    def test_the_issuer(self):
        env = {
            "SPM_LICENSE_KEY": str(self.d / "k.pem"),
            "SPM_ISSUED_DIR": str(self.d / "发证"),
        }
        for day, (issuer_says, _) in self.DATES.items():
            with self.subTest(day), mock.patch.dict(os.environ, env):
                r = lt.do_issue(
                    None, "客户", CODE, day, self.d / day, self.d / "led"
                )
                if issuer_says is None:
                    self.assertTrue(r["ok"], r)
                else:
                    self.assertFalse(r["ok"])
                    self.assertIn(issuer_says, r["msg"])
                    self.assertFalse((self.d / day / "license.lic").exists())

    def test_the_app_importing_and_starting(self):
        import json

        for day, (_, app_says) in self.DATES.items():
            with self.subTest(day):
                w = self.d / ("app-" + day)
                w.mkdir()
                f = w / "in.lic"
                f.write_text(
                    json.dumps(ml.issue(self.k, "J", self.m, day)), "utf-8"
                )
                ok, why = self.lic.import_license(f, w, self.pub, self.m)
                self.assertEqual(ok, app_says is None, why)
                (w / "license.lic").write_bytes(f.read_bytes())
                ok, why = self.lic.check(w, None, self.pub, self.m)
                self.assertEqual(ok, app_says is None, why)
                self.assertIn(app_says or "有效", why)
