import base64
import ctypes
import sys
import types
import unittest
from unittest.mock import patch

from spm_report import secret
from tests.settings_support import PW, tmp


class StoredPassword(unittest.TestCase):
    def setUp(self):
        # the "dev:" form is what a computer without Windows stores; on Windows it is DPAPI (WindowsPassword below)
        patcher = patch.object(sys, "platform", "linux")
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_a_password_round_trips_on_this_computer_and_is_not_readable_in_the_stored_text(
        self,
    ):
        d = tmp()
        blob = secret.protect(PW, d)
        self.assertTrue(blob.startswith("dev:"))
        self.assertNotIn("t3st", blob)
        self.assertNotIn(base64.b64encode(PW.encode()).decode(), blob)
        self.assertEqual(secret.unprotect(blob, d), PW)

    def test_the_key_file_is_made_once_with_32_random_bytes_and_reused(self):
        d = tmp()
        a = secret.protect("one", d)
        key = (d / ".dev_key").read_bytes()
        self.assertEqual(len(key), 32)
        b = secret.protect("one", d)
        self.assertEqual(a, b)
        self.assertEqual((d / ".dev_key").read_bytes(), key)

    def test_a_password_longer_than_the_key_and_a_single_character_both_round_trip(
        self,
    ):
        d = tmp()
        for text in ("x", "y" * 33, "很长" * 40, "a" * 64, " "):
            with self.subTest(n=len(text)):
                self.assertEqual(
                    secret.unprotect(secret.protect(text, d), d), text
                )

    def test_the_xor_uses_the_key_bytes_in_order_and_wraps_after_32(self):
        d = tmp()
        key = bytes(range(1, 33))
        (d / ".dev_key").write_bytes(key)
        text = "A" * 34
        blob = secret.protect(text, d)
        raw = base64.b64decode(blob[4:])
        self.assertEqual(raw, bytes(65 ^ key[i % 32] for i in range(34)))

    def test_another_folder_has_another_key_so_the_blob_does_not_open_there(
        self,
    ):
        a, b = tmp(), tmp()
        blob = secret.protect(PW, a)
        try:
            other = secret.unprotect(blob, b)
        except UnicodeDecodeError:
            return
        self.assertNotEqual(other, PW)

    def test_an_empty_blob_is_an_empty_password_and_an_unknown_kind_is_refused(
        self,
    ):
        d = tmp()
        self.assertEqual(secret.unprotect("", d), "")
        with self.assertRaisesRegex(ValueError, "看不懂的密码格式"):
            secret.unprotect("rot13:YWJj", d)
        with self.assertRaises(ValueError):
            secret.unprotect("noprefix", d)

    def test_an_empty_password_round_trips(self):
        d = tmp()
        self.assertEqual(secret.protect("", d), "dev:")
        self.assertEqual(secret.unprotect("dev:", d), "")


class WindowsPassword(unittest.TestCase):
    def setUp(self):
        self.calls, self.freed, self.keep = [], [], []
        outer = self

        def crypt(name):
            def fn(src, desc, ent, res, prompt, flags, out):
                blob = src._obj
                data = ctypes.string_at(blob.pbData, blob.cbData)
                outer.calls.append((name, data, desc, ent, res, prompt, flags))
                if outer.fail:
                    return 0
                result = bytes(reversed(data))
                buf = ctypes.create_string_buffer(result, len(result))
                outer.keep.append(buf)
                out._obj.cbData = len(result)
                out._obj.pbData = ctypes.cast(
                    buf, ctypes.POINTER(ctypes.c_char)
                )
                return 1

            return fn

        self.fail = False
        self.windll = types.SimpleNamespace(
            crypt32=types.SimpleNamespace(
                CryptProtectData=crypt("protect"),
                CryptUnprotectData=crypt("unprotect"),
            ),
            kernel32=types.SimpleNamespace(
                LocalFree=lambda p: outer.freed.append(p)
            ),
        )

    def patches(self):
        return (
            patch.object(sys, "platform", "win32"),
            patch("ctypes.windll", self.windll, create=True),
        )

    def test_protecting_hands_the_utf8_bytes_to_the_current_user_encryption_with_a_label(
        self,
    ):
        a, b = self.patches()
        with a, b:
            blob = secret.protect(PW, tmp())
        self.assertTrue(blob.startswith("dpapi:"))
        name, data, desc, ent, res, prompt, flags = self.calls[0]
        self.assertEqual(
            (name, data, desc, ent, res, prompt, flags),
            ("protect", PW.encode("utf-8"), "SPM报告", None, None, None, 1),
        )
        self.assertEqual(
            base64.b64decode(blob[6:]), bytes(reversed(PW.encode("utf-8")))
        )
        self.assertEqual(len(self.freed), 1)

    def test_unprotecting_reverses_it_with_no_label_and_frees_the_system_buffer(
        self,
    ):
        a, b = self.patches()
        with a, b:
            blob = secret.protect(PW, tmp())
            self.calls.clear()
            self.freed.clear()
            self.assertEqual(secret.unprotect(blob, tmp()), PW)
        name, data, desc, ent, res, prompt, flags = self.calls[0]
        self.assertEqual(
            (name, desc, ent, res, prompt, flags),
            ("unprotect", None, None, None, None, 1),
        )
        self.assertEqual(len(self.freed), 1)

    def test_a_failure_says_the_ciphertext_may_come_from_another_computer_or_user_and_nothing_is_freed(
        self,
    ):
        self.fail = True
        a, b = self.patches()
        with a, b:
            with self.assertRaises(OSError) as ctx:
                secret.unprotect(
                    "dpapi:" + base64.b64encode(b"abc").decode(), tmp()
                )
            self.assertEqual(
                str(ctx.exception),
                "Windows 加密/解密失败（密文可能来自别的电脑或别的 Windows 用户）",
            )
            with self.assertRaises(OSError) as ctx:
                secret.protect("x", tmp())
            self.assertEqual(
                str(ctx.exception),
                "Windows 加密/解密失败（密文可能来自别的电脑或别的 Windows 用户）",
            )
        self.assertEqual(self.freed, [])

    def test_the_whole_result_comes_back_even_with_a_zero_byte_inside_and_that_very_buffer_is_freed(
        self,
    ):
        a, b = self.patches()
        with a, b:
            blob = secret.protect("a\x00b", tmp())
        self.assertEqual(base64.b64decode(blob[6:]), b"b\x00a")
        self.assertEqual(len(self.freed), 1)
        freed = ctypes.cast(self.freed[0], ctypes.c_void_p).value
        self.assertEqual(freed, ctypes.addressof(self.keep[-1]))

    def test_no_key_file_is_made_on_windows(self):
        d = tmp()
        a, b = self.patches()
        with a, b:
            secret.protect("x", d)
        self.assertFalse((d / ".dev_key").exists())


if __name__ == "__main__":
    unittest.main()
