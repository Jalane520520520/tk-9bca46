import datetime
import json
import shutil
import unittest
from unittest import mock

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from spm_report import license as lic
from tests.access_support import A, B, Isolated, issue, pub_of, tmp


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
        self.assertFalse((self.dir / "last_seen.json").exists())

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
            (False, "安装证书已过期（到期日 2026-06-01），请联系供应商续期。"),
        )

    def test_turning_the_clock_back_does_not_bring_an_expired_certificate_back(
        self,
    ):
        self.put(issue(self.key, expires="2026-06-01"))
        self.assertFalse(self.chk(datetime.date(2026, 7, 1))[0])
        self.assertFalse(self.chk(datetime.date(2026, 5, 1))[0])
        self.assertEqual(
            lic.read_last_seen(self.dir, A, None),
            datetime.date.fromisoformat("2026-07-01"),
        )

    def test_the_latest_date_seen_is_remembered_and_the_earlier_one_never_replaces_it(
        self,
    ):
        self.put(issue(self.key, expires="2027-01-01"))
        self.chk(datetime.date(2026, 7, 1))
        self.chk(datetime.date(2026, 6, 1))
        self.assertEqual(
            lic.read_last_seen(self.dir, A, None),
            datetime.date.fromisoformat("2026-07-01"),
        )
        self.chk(datetime.date(2026, 8, 1))
        self.assertEqual(
            lic.read_last_seen(self.dir, A, None),
            datetime.date.fromisoformat("2026-08-01"),
        )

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
        self.assertFalse((self.dir / "last_seen.json").exists())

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
        self.assertFalse((self.dir / "last_seen.json").exists())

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
                    (
                        False,
                        f"证书到期日（{bad}）无效，请联系供应商重新签发证书。",
                    ),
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
            (False, "安装证书已过期（到期日 2020-01-01），请联系供应商续期。"),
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
