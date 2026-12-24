import datetime
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from make_license import issue, pub_b64

from spm_report import license as lic

A, B = "AAAA-1111-BBBB-2222", "CCCC-3333-DDDD-4444"


class LicenseTest(unittest.TestCase):
    def setUp(self):
        self.key = Ed25519PrivateKey.generate()
        self.pub = pub_b64(self.key)
        self.dir = Path(tempfile.mkdtemp())
        self._pd = os.environ.get("ProgramData")
        os.environ["ProgramData"] = tempfile.mkdtemp()
        self.addCleanup(
            lambda: (
                os.environ.pop("ProgramData", None)
                if self._pd is None
                else os.environ.__setitem__("ProgramData", self._pd)
            )
        )

    def put(self, d):
        (self.dir / lic.LICENSE_NAME).write_text(
            json.dumps(d, ensure_ascii=False), "utf-8"
        )

    def chk(self, machine=A, today=None):
        return lic.check(
            self.dir, today=today, public_key_b64=self.pub, machine=machine
        )

    def test_no_file_shows_machine_code_and_writes_file(self):
        ok, why = self.chk()
        self.assertFalse(ok)
        self.assertEqual(why, lic.M_NO + A)
        self.assertIn(A, (self.dir / lic.CODE_NAME).read_text("utf-8"))

    def test_valid_for_this_machine(self):
        self.put(issue(self.key, "SPM客户", A))
        self.assertTrue(self.chk()[0])

    def test_edit_any_field_rejected(self):
        for field, val in (
            ("customer", "别人"),
            ("machine", B),
            ("expires", "2099-01-01"),
        ):
            d = issue(self.key, "SPM客户", A)
            d[field] = val
            self.put(d)
            ok, why = self.chk()
            self.assertFalse(ok, field)
            self.assertEqual(why, lic.M_BAD)

    def test_copied_to_other_machine_rejected(self):
        self.put(issue(self.key, "SPM客户", A))
        ok, why = self.chk(machine=B)
        self.assertFalse(ok)
        self.assertIn(lic.M_OTHER, why)
        self.assertIn(B, why)

    def test_other_key_rejected(self):
        self.put(issue(Ed25519PrivateKey.generate(), "SPM客户", A))
        self.assertEqual(self.chk()[1], lic.M_BAD)

    def test_expired_and_clock_rewind(self):
        self.put(issue(self.key, "SPM客户", A, expires="2026-01-02"))
        self.assertTrue(self.chk(today=datetime.date(2026, 1, 1))[0])
        ok, why = self.chk(today=datetime.date(2026, 1, 5))
        self.assertFalse(ok)
        self.assertIn("安装证书已过期（到期日 2026-01-02）", why)
        ok, why = self.chk(today=datetime.date(2026, 1, 1))
        self.assertFalse(ok)
        self.assertIn("系统日期早于本机已记录的日期", why)

    def test_import_good_license(self):
        src = Path(tempfile.mkdtemp()) / "license (1).lic"
        src.write_text(json.dumps(issue(self.key, "测试", A)), "utf-8")
        ok, msg = lic.import_license(src, self.dir, self.pub, A)
        self.assertTrue(ok)
        self.assertEqual(msg, "证书已导入，请重新启动软件")
        self.assertTrue(self.chk()[0])

    def test_import_other_machine_keeps_old(self):
        self.put(issue(self.key, "测试", A))
        src = Path(tempfile.mkdtemp()) / "b.lic"
        src.write_text(json.dumps(issue(self.key, "测试", B)), "utf-8")
        ok, msg = lic.import_license(src, self.dir, self.pub, A)
        self.assertFalse(ok)
        self.assertIn("与本机不匹配", msg)
        self.assertEqual(
            json.loads((self.dir / lic.LICENSE_NAME).read_text("utf-8"))[
                "machine"
            ],
            A,
        )
        self.assertTrue(self.chk()[0])

    def test_import_garbage_without_old(self):
        src = Path(tempfile.mkdtemp()) / "x.lic"
        src.write_text("乱码", "utf-8")
        ok, msg = lic.import_license(src, self.dir, self.pub, A)
        self.assertFalse(ok)
        self.assertEqual(msg, lic.M_BAD)
        self.assertFalse((self.dir / lic.LICENSE_NAME).exists())

    def test_popup_machine_code_on_own_line(self):
        sentence, code = lic._popup_lines(lic.M_NO + "8B50-263B-6811-3347")
        self.assertEqual(code, "8B50-263B-6811-3347")
        self.assertNotIn("8B50", sentence)

    def test_popup_plain_message_has_no_code(self):
        sentence, code = lic._popup_lines(lic.M_IMPORTED)
        self.assertEqual(code, "")
        self.assertEqual(sentence, lic.M_IMPORTED)

    def _src(self, d, name="n.lic"):
        p = Path(tempfile.mkdtemp()) / name
        p.write_text(json.dumps(d), "utf-8")
        return p

    def test_import_crash_mid_write_keeps_old(self):
        self.put(issue(self.key, "旧", A))
        with mock.patch.object(lic.os, "replace", side_effect=OSError("断电")):
            ok, _msg = lic.import_license(
                self._src(issue(self.key, "新", A)), self.dir, self.pub, A
            )
        self.assertFalse(ok)
        self.assertEqual(
            json.loads((self.dir / lic.LICENSE_NAME).read_text("utf-8"))[
                "customer"
            ],
            "旧",
        )
        self.assertTrue(self.chk()[0])

    def test_import_unwritable_folder_says_why(self):
        with mock.patch.object(
            lic.os, "replace", side_effect=PermissionError("只读")
        ):
            ok, msg = lic.import_license(
                self._src(issue(self.key, "新", A)), self.dir, self.pub, A
            )
        self.assertFalse(ok)
        self.assertIn("无法将证书写入安装目录", msg)

    def test_import_keeps_every_old_license(self):
        a, b = issue(self.key, "一", A), issue(self.key, "二", A)
        self.put(a)
        lic.import_license(self._src(b), self.dir, self.pub, A)
        lic.import_license(
            self._src(issue(self.key, "三", A)), self.dir, self.pub, A
        )
        self.assertTrue((self.dir / f"license_旧_{a['serial']}.lic").exists())
        self.assertTrue((self.dir / f"license_旧_{b['serial']}.lic").exists())

    def test_machine_code_shape_and_stable(self):
        c = lic.machine_code()
        self.assertRegex(c, r"^[0-9A-F]{4}(-[0-9A-F]{4}){3}$")
        self.assertEqual(c, lic.machine_code())

    def test_real_key_dev_license(self):
        ok, why = lic.check()
        self.assertTrue(ok, why)


if __name__ == "__main__":
    unittest.main()
