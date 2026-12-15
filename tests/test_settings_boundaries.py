import base64
import configparser
import ctypes
import os
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest.mock import patch

from spm_report import config, secret, ui_settings
from spm_report.config import ReportConfig, Settings

PW = "t3st-pa55 密码"


def tmp() -> Path:
    return Path(tempfile.mkdtemp())


def write_bom(path: Path, text: str):
    path.write_bytes(b"\xef\xbb\xbf" + text.encode("utf-8"))


class ServerString(unittest.TestCase):
    def test_a_local_instance_is_written_as_typed(self):
        self.assertEqual(
            config.server_string("本机", ".\\SQLEXPRESS", "9999"),
            ".\\SQLEXPRESS",
        )
        self.assertEqual(config.server_string("", "PC01", "1433"), "PC01")

    def test_a_remote_host_gets_its_port_and_1433_when_none_is_typed(self):
        self.assertEqual(
            config.server_string("远端", "192.168.1.8", "1500"),
            "192.168.1.8,1500",
        )
        self.assertEqual(
            config.server_string("远端", "192.168.1.8"), "192.168.1.8,1433"
        )
        self.assertEqual(
            config.server_string("远端", "192.168.1.8", ""), "192.168.1.8,1433"
        )

    def test_a_remote_computer_and_instance_name_is_left_alone_because_the_browser_service_gives_the_port(
        self,
    ):
        self.assertEqual(
            config.server_string("远端", "PC01\\SPM", "1500"), "PC01\\SPM"
        )


class SettingsDefaults(unittest.TestCase):
    def test_nothing_connected_by_default(self):
        s = Settings()
        self.assertEqual(
            (
                s.source,
                s.server,
                s.auth,
                s.user,
                s.password,
                s.driver,
                s.databases,
                s.mode,
                s.host,
                s.port,
            ),
            ("none", "", "windows", "", "", "auto", [], "", "", ""),
        )
        self.assertEqual(s.output_dir.name, "振动测量报告")
        a, b = Settings(), Settings()
        a.databases.append("X")
        self.assertEqual(b.databases, [])

    def test_the_report_default_is_the_vibration_title_and_the_five_ending_words(
        self,
    ):
        r = ReportConfig()
        self.assertEqual(r.title, "旋转机械振动测试报告")
        self.assertEqual(r.ending, ["目的", "测量", "工况", "校核", "评价"])
        self.assertEqual(
            (
                r.page2,
                r.note,
                r.limits,
                r.footer_lines,
                r.signatures,
                r.page2_labels,
                r.techniques,
                r.header_logo,
            ),
            (True, "", [], [], [], [], {}, None),
        )
        self.assertEqual(r.picture_dir, config.ROOT / "pictures")


class Folders(unittest.TestCase):
    def test_documents_is_under_the_home_folder_else_the_home_folder_itself(
        self,
    ):
        home = tmp()
        with patch.object(Path, "home", return_value=home):
            self.assertEqual(config.documents_dir(), home)
            (home / "Documents").mkdir()
            self.assertEqual(config.documents_dir(), home / "Documents")
            self.assertEqual(
                config.default_output_dir(), home / "Documents" / "振动测量报告"
            )

    def fake_winreg(self, value=None, error=None):
        class Key:
            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

        mod = types.ModuleType("winreg")
        mod.HKEY_CURRENT_USER = "HKCU"
        mod.calls = []

        def open_key(root, sub):
            mod.calls.append((root, sub))
            if error:
                raise error
            return Key()

        mod.OpenKey = open_key
        mod.QueryValueEx = lambda k, name: (
            (value, 1)
            if name == "Personal"
            else (_ for _ in ()).throw(OSError())
        )
        return mod

    def test_on_windows_the_documents_folder_comes_from_the_registry_even_when_moved_to_another_drive(
        self,
    ):
        moved, home = tmp(), tmp()
        reg = self.fake_winreg(value="$SPM_TEST_DOCS")
        with (
            patch.object(sys, "platform", "win32"),
            patch.dict(sys.modules, {"winreg": reg}),
            patch.dict(os.environ, {"SPM_TEST_DOCS": str(moved)}),
            patch.object(Path, "home", return_value=home),
        ):
            self.assertEqual(config.documents_dir(), moved)
        self.assertEqual(
            reg.calls,
            [
                (
                    "HKCU",
                    r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders",
                )
            ],
        )

    def test_on_windows_a_missing_folder_or_registry_error_falls_back_to_the_home_folder(
        self,
    ):
        home = tmp()
        for reg in (
            self.fake_winreg(value=str(home / "gone")),
            self.fake_winreg(error=OSError("no key")),
        ):
            with (
                patch.object(sys, "platform", "win32"),
                patch.dict(sys.modules, {"winreg": reg}),
                patch.object(Path, "home", return_value=home),
            ):
                self.assertEqual(config.documents_dir(), home)


class SavingConnection(unittest.TestCase):
    def values(self, **kw):
        base = {
            "模式": "远端",
            "主机": "10.0.0.5",
            "端口": "1500",
            "登录方式": "sql",
            "账号": "reader",
            "密码": PW,
            "数据库": "SPM_A,SPM_B",
        }
        base.update(kw)
        return base

    def read(self, path):
        cp = configparser.ConfigParser(interpolation=None)
        cp.optionxform = str
        cp.read(path, encoding="utf-8")
        return cp["数据源"]

    def test_the_window_values_are_written_and_the_password_only_as_ciphertext(
        self,
    ):
        d = tmp()
        p = d / "settings.ini"
        config.save_db_settings(self.values(), p)
        sec = self.read(p)
        self.assertEqual(
            (
                sec["类型"],
                sec["模式"],
                sec["主机"],
                sec["端口"],
                sec["登录方式"],
                sec["账号"],
                sec["数据库"],
            ),
            ("sql", "远端", "10.0.0.5", "1500", "sql", "reader", "SPM_A,SPM_B"),
        )
        self.assertEqual(sec["服务器"], "10.0.0.5,1500")
        self.assertEqual(sec["密码"], "")
        self.assertTrue(sec["密码密文"].startswith(("dev:", "dpapi:")))
        self.assertNotIn(PW, p.read_text(encoding="utf-8"))
        self.assertNotIn("t3st", p.read_text(encoding="utf-8"))

    def test_the_saved_password_reads_back_and_the_whole_connection_round_trips(
        self,
    ):
        p = tmp() / "settings.ini"
        config.save_db_settings(self.values(), p)
        s = config.load_settings(p)
        self.assertEqual(
            (
                s.source,
                s.mode,
                s.host,
                s.port,
                s.auth,
                s.user,
                s.password,
                s.server,
                s.databases,
            ),
            (
                "sql",
                "远端",
                "10.0.0.5",
                "1500",
                "sql",
                "reader",
                PW,
                "10.0.0.5,1500",
                ["SPM_A", "SPM_B"],
            ),
        )

    def test_no_password_typed_means_no_ciphertext_and_no_key_file(self):
        d = tmp()
        config.save_db_settings(self.values(密码=""), d / "settings.ini")
        self.assertEqual(self.read(d / "settings.ini")["密码密文"], "")
        self.assertFalse((d / ".dev_key").exists())

    def test_a_local_instance_has_no_port_in_the_server_and_the_database_choice_is_left_when_not_given(
        self,
    ):
        p = tmp() / "settings.ini"
        config.save_db_settings(
            self.values(模式="本机", 主机=".\\SQLEXPRESS", 数据库="SPM_A"), p
        )
        config.save_db_settings(
            {
                k: v
                for k, v in self.values(
                    模式="本机", 主机=".\\SQLEXPRESS"
                ).items()
                if k != "数据库"
            },
            p,
        )
        sec = self.read(p)
        self.assertEqual(sec["服务器"], ".\\SQLEXPRESS")
        self.assertEqual(sec["数据库"], "SPM_A")

    def test_missing_keys_are_written_empty_and_other_sections_are_kept(self):
        p = tmp() / "settings.ini"
        p.write_text(
            "[别的]\nkeep = 1\n[数据源]\n输出文件夹 = D:\\报告\n账号 = old\n",
            encoding="utf-8",
        )
        config.save_db_settings({"模式": "本机", "主机": "PC"}, p)
        cp = configparser.ConfigParser(interpolation=None)
        cp.optionxform = str
        cp.read(p, encoding="utf-8")
        self.assertEqual(cp["别的"]["keep"], "1")
        self.assertEqual(cp["数据源"]["输出文件夹"], "D:\\报告")
        self.assertEqual(
            (
                cp["数据源"]["账号"],
                cp["数据源"]["端口"],
                cp["数据源"]["登录方式"],
            ),
            ("", "", ""),
        )

    def test_a_settings_file_with_a_bom_is_read_and_written_back_without_losing_its_keys(
        self,
    ):
        p = tmp() / "settings.ini"
        write_bom(p, "[数据源]\n类型 = sql\n账号 = 小王\n")
        config.save_db_settings(self.values(), p)
        self.assertEqual(self.read(p)["账号"], "reader")


class LoadingConnection(unittest.TestCase):
    def load(self, text, bom=False):
        p = tmp() / "settings.ini"
        if bom:
            write_bom(p, text)
        else:
            p.write_text(text, encoding="utf-8")
        return config.load_settings(p), p

    def test_no_file_means_the_defaults(self):
        s = config.load_settings(tmp() / "nope.ini")
        self.assertEqual((s.source, s.server), ("none", ""))

    def test_a_file_without_the_section_means_the_defaults_too(self):
        s, _ = self.load("[别的]\nx = 1\n")
        self.assertEqual(
            (s.source, s.auth, s.driver, s.databases),
            ("none", "windows", "auto", []),
        )

    def test_every_key_is_read_trimmed_with_type_and_login_lowercased(self):
        s, _ = self.load(
            "[数据源]\n类型 =  SQL \n服务器 =  .\\SQLEXPRESS \n登录方式 =  SQL \n账号 =  reader \n密码 = plain-pass\n"
            "驱动 = ODBC Driver 17 for SQL Server\n数据库 = A , B,, C \n"
        )
        self.assertEqual(
            (
                s.source,
                s.server,
                s.auth,
                s.user,
                s.password,
                s.driver,
                s.databases,
            ),
            (
                "sql",
                ".\\SQLEXPRESS",
                "sql",
                "reader",
                "plain-pass",
                "ODBC Driver 17 for SQL Server",
                ["A", "B", "C"],
            ),
        )

    def test_a_notepad_bom_does_not_hide_the_first_key(self):
        s, _ = self.load("[数据源]\n类型 = sql\n账号 = reader\n", bom=True)
        self.assertEqual((s.source, s.user), ("sql", "reader"))

    def test_a_blank_driver_means_auto(self):
        s, _ = self.load("[数据源]\n驱动 =   \n")
        self.assertEqual(s.driver, "auto")

    def test_mode_and_host_decide_the_server_when_both_are_given(self):
        s, _ = self.load(
            "[数据源]\n服务器 = old\n模式 = 远端\n主机 = 10.0.0.5\n端口 = 1500\n"
        )
        self.assertEqual(
            (s.server, s.mode, s.host, s.port),
            ("10.0.0.5,1500", "远端", "10.0.0.5", "1500"),
        )
        s, _ = self.load("[数据源]\n服务器 = old\n模式 = 远端\n")
        self.assertEqual(s.server, "old")
        s, _ = self.load("[数据源]\n服务器 = old\n主机 = 10.0.0.5\n")
        self.assertEqual(s.server, "old")

    def test_the_old_out_folder_counts_as_not_set_and_other_folders_are_used(
        self,
    ):
        s, _ = self.load("[数据源]\n输出文件夹 = out\n")
        self.assertEqual(s.output_dir.name, "振动测量报告")
        s, _ = self.load("[数据源]\n输出文件夹 = 我的报告\n")
        self.assertEqual(s.output_dir, config.ROOT / "我的报告")
        absolute = tmp() / "reports"
        s, _ = self.load(f"[数据源]\n输出文件夹 = {absolute}\n")
        self.assertEqual(s.output_dir, absolute)
        s, _ = self.load("[数据源]\n输出文件夹 =   \n")
        self.assertEqual(s.output_dir.name, "振动测量报告")

    def test_a_password_that_cannot_be_decrypted_here_is_treated_as_empty_not_an_error(
        self,
    ):
        s, _ = self.load("[数据源]\n密码 = plain\n密码密文 = dev:@@@\n")
        self.assertEqual(s.password, "")
        s, _ = self.load("[数据源]\n密码 = plain\n密码密文 = wat:AAAA\n")
        self.assertEqual(s.password, "")

    def test_the_ciphertext_wins_over_a_plain_password(self):
        d = tmp()
        p = d / "settings.ini"
        p.write_text(
            "[数据源]\n密码 = plain\n密码密文 = "
            + secret.protect("from-cipher", d)
            + "\n",
            encoding="utf-8",
        )
        self.assertEqual(config.load_settings(p).password, "from-cipher")

    def test_percent_signs_in_values_are_not_interpolated(self):
        s, _ = self.load("[数据源]\n密码 = 50%off\n账号 = a%b\n")
        self.assertEqual((s.password, s.user), ("50%off", "a%b"))


class LoadingReport(unittest.TestCase):
    def load(self, body, bom=False):
        p = tmp() / "report.ini"
        text = "[报告]\n" + body
        if bom:
            write_bom(p, text)
        else:
            p.write_text(text, encoding="utf-8")
        return config.load_report(p)

    def test_no_file_means_the_defaults(self):
        r = config.load_report(tmp() / "nope.ini")
        self.assertEqual(
            (r.title, r.ending, r.page2),
            (
                "旋转机械振动测试报告",
                ["目的", "测量", "工况", "校核", "评价"],
                True,
            ),
        )

    def test_a_file_without_the_section_keeps_the_defaults_but_gets_the_page_two_names(
        self,
    ):
        p = tmp() / "report.ini"
        p.write_text("[别的]\nx=1\n", encoding="utf-8")
        r = config.load_report(p)
        self.assertEqual(r.title, "旋转机械振动测试报告")
        self.assertEqual(
            r.page2_labels,
            [
                "振动　频谱",
                "振动　时域波形",
                "冲击脉冲　频谱",
                "冲击脉冲　时域波形",
            ],
        )

    def test_text_options_are_read_and_trimmed(self):
        r = self.load(
            "标题 =  我的报告 \n表下备注 =  说明 \n页眉图片 = logo.png\n测点图片文件夹 = 图\n"
        )
        self.assertEqual(
            (r.title, r.note, r.header_logo, r.picture_dir),
            ("我的报告", "说明", config.ROOT / "logo.png", config.ROOT / "图"),
        )

    def test_without_a_logo_or_picture_folder_nothing_changes(self):
        r = self.load("标题 = x\n页眉图片 =   \n测点图片文件夹 =  \n")
        self.assertIsNone(r.header_logo)
        self.assertEqual(r.picture_dir, config.ROOT / "pictures")

    def test_multi_line_options_become_lists_without_blank_lines(self):
        r = self.load(
            "页脚文字 = 第一行\n    第二行\n\n    第三行\n限值说明 = 甲\n    乙\n签字栏 = 工作负责人\n    审核人\n第二页图名 = 图一\n    图二\n"
        )
        self.assertEqual(r.footer_lines, ["第一行", "第二行", "第三行"])
        self.assertEqual(r.limits, ["甲", "乙"])
        self.assertEqual(r.signatures, ["工作负责人", "审核人"])
        self.assertEqual(r.page2_labels, ["图一", "图二"])

    def test_the_ending_words_are_split_on_commas_and_a_blank_keeps_the_defaults(
        self,
    ):
        self.assertEqual(
            self.load("结尾 = 甲, 乙 ,, 丙\n").ending, ["甲", "乙", "丙"]
        )
        self.assertEqual(
            self.load("结尾 =  \n").ending,
            ["目的", "测量", "工况", "校核", "评价"],
        )

    def test_page_two_is_on_for_yes_forms_and_off_for_anything_else(self):
        for word in ("是", "yes", "true", "1", " 是 "):
            with self.subTest(word=word):
                self.assertTrue(self.load(f"第二页 = {word}\n").page2)
        for word in ("否", "no", "0", "false", "YES2"):
            with self.subTest(word=word):
                self.assertFalse(self.load(f"第二页 = {word}\n").page2)
        self.assertTrue(self.load("标题 = x\n").page2)

    def test_technique_names_and_units_come_from_the_database_name_list(self):
        p = tmp() / "report.ini"
        p.write_text(
            "[报告]\n标题 = x\n[测量技术]\nVel = 速度 RMS|mm/sec\nAcc = 加速度|\nHDm = |HDn\nDisp =  位移 \n",
            encoding="utf-8",
        )
        r = config.load_report(p)
        self.assertEqual(
            r.techniques,
            {
                "Vel": ("速度 RMS", "mm/sec"),
                "Acc": ("加速度", ""),
                "HDm": ("HDm", "HDn"),
                "Disp": ("位移", ""),
            },
        )

    def test_the_key_case_of_technique_names_is_kept_and_a_bom_is_tolerated(
        self,
    ):
        p = tmp() / "report.ini"
        write_bom(
            p, "[报告]\n标题 = 带 BOM\n[测量技术]\nHDm = 冲击\nhdc = 另一个\n"
        )
        r = config.load_report(p)
        self.assertEqual(r.title, "带 BOM")
        self.assertEqual(set(r.techniques), {"HDm", "hdc"})


class StoredPassword(unittest.TestCase):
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


class WindowReportSettings(unittest.TestCase):
    def setUp(self):
        self.report = patch.object(
            ui_settings,
            "load_report",
            return_value=ReportConfig(title="默认表头"),
        )
        self.report.start()
        self.addCleanup(self.report.stop)

    def path(self, text=None):
        p = tmp() / "ui_settings.json"
        if text is not None:
            p.write_text(text, encoding="utf-8")
        return p

    def test_without_a_file_the_title_is_the_report_title_and_the_speed_limits_are_from_the_photo(
        self,
    ):
        ui = ui_settings.load(self.path())
        self.assertEqual(ui["title"], "默认表头")
        self.assertEqual(
            ui["thresholds"],
            {
                "HDm": {},
                "HDc": {},
                "速度 RMS": {"正常": 2.8, "预警": 4.5, "停机": 7.2},
            },
        )
        self.assertEqual(ui["device_thresholds"], {})

    def test_changing_the_loaded_defaults_does_not_change_the_next_load(self):
        ui = ui_settings.load(self.path())
        ui["thresholds"]["速度 RMS"]["预警"] = 99
        ui["thresholds"]["HDm"]["x"] = 1
        again = ui_settings.load(self.path())
        self.assertEqual(again["thresholds"]["速度 RMS"]["预警"], 4.5)
        self.assertEqual(again["thresholds"]["HDm"], {})

    def test_a_saved_title_is_cleaned_and_a_saved_blank_title_stays_blank(self):
        ui = ui_settings.load(self.path('{"title": "  新\\t表头\\u0000 "}'))
        self.assertEqual(ui["title"], "新表头")
        ui = ui_settings.load(self.path('{"title": ""}'))
        self.assertEqual(ui["title"], "")
        ui = ui_settings.load(self.path('{"title": null}'))
        self.assertEqual(ui["title"], "")
        ui = ui_settings.load(self.path('{"thresholds": {}}'))
        self.assertEqual(ui["title"], "默认表头")

    def test_saved_limits_replace_the_default_of_that_technique_only(self):
        ui = ui_settings.load(
            self.path(
                '{"thresholds": {"速度 RMS": {"预警": 5}, "HDm": {"停机": 40}}}'
            )
        )
        self.assertEqual(ui["thresholds"]["速度 RMS"], {"预警": 5})
        self.assertEqual(ui["thresholds"]["HDm"], {"停机": 40})
        self.assertEqual(ui["thresholds"]["HDc"], {})

    def test_per_device_limits_are_cleaned_and_only_dict_entries_are_kept(self):
        ui = ui_settings.load(
            self.path(
                '{"device_thresholds": {"YM-7001": {"HDm": {"预警": "30", "停机": "x"}}, "PG": 5, "7": {}}}'
            )
        )
        self.assertEqual(set(ui["device_thresholds"]), {"YM-7001", "7"})
        self.assertEqual(
            ui["device_thresholds"]["YM-7001"]["HDm"], {"预警": 30.0}
        )
        self.assertEqual(ui["device_thresholds"]["7"]["HDc"], {})
        ui = ui_settings.load(self.path('{"device_thresholds": [1]}'))
        self.assertEqual(ui["device_thresholds"], {})

    def test_save_then_load_keeps_chinese_text_readable_in_the_file(self):
        p = self.path()
        ui_settings.save(
            {"title": "表头", "thresholds": {"HDm": {"预警": 5}}}, p
        )
        self.assertIn("表头", p.read_text(encoding="utf-8"))
        self.assertIn("\n  ", p.read_text(encoding="utf-8"))
        ui = ui_settings.load(p)
        self.assertEqual(
            (ui["title"], ui["thresholds"]["HDm"]), ("表头", {"预警": 5})
        )

    def test_a_device_uses_its_own_limits_or_the_common_ones(self):
        ui = {
            "thresholds": {"a": 1},
            "device_thresholds": {"YM-7001": {"b": 2}},
        }
        self.assertEqual(ui_settings.for_device(ui, "YM-7001"), {"b": 2})
        self.assertEqual(ui_settings.for_device(ui, "PG-7006"), {"a": 1})
        self.assertEqual(
            ui_settings.for_device({"thresholds": {"a": 1}}, "X"), {"a": 1}
        )
        self.assertEqual(
            ui_settings.for_device(
                {"thresholds": {"a": 1}, "device_thresholds": {"X": {}}}, "X"
            ),
            {},
        )

    def test_numbers_typed_in_the_window(self):
        pn = ui_settings.parse_number
        for text, want in (
            ("4.5", 4.5),
            (" 7 ", 7.0),
            ("0", 0.0),
            ("-2.5", -2.5),
            ("1e3", 1000.0),
            ("", None),
            (None, None),
            ("  ", None),
            ("abc", None),
            ("4,5", None),
            ("nan", None),
            ("inf", None),
            ("-inf", None),
            ("1e999", None),
        ):
            with self.subTest(text=text):
                self.assertEqual(pn(text), want)
        self.assertIsInstance(pn("7"), float)

    def test_a_title_loses_control_characters_but_keeps_spaces_and_unicode(
        self,
    ):
        ct = ui_settings.clean_title
        self.assertEqual(ct("a\x00b\x1fc\x7fd\te\nf\rg"), "abcdefg")
        self.assertEqual(ct("  甲 乙　丙  "), "甲 乙　丙")
        self.assertEqual(ct("\x1f"), "")
        self.assertEqual(ct("a b"), "a b")
        self.assertEqual(ct(" "), "")

    def test_limits_from_the_web_or_a_file_keep_only_known_techniques_levels_and_real_numbers(
        self,
    ):
        got = ui_settings.clean_thresholds(
            {
                "HDm": {"正常": "1", "预警": 2.5, "停机": ""},
                "未知": {"正常": 1},
                "速度 RMS": {"正常": "x", "预警": 0, "别的": 5, "停机": None},
                "HDc": "bad",
            }
        )
        self.assertEqual(got["HDm"], {"正常": 1.0, "预警": 2.5})
        self.assertEqual(got["速度 RMS"], {"预警": 0.0})
        self.assertEqual(got["HDc"], {})
        self.assertNotIn("未知", got)
        from spm_report.render_report import ITEMS

        self.assertEqual(list(got), [label for label, _ in ITEMS])
        self.assertEqual(ui_settings.clean_thresholds("nope")["HDm"], {})
        self.assertEqual(ui_settings.clean_thresholds(None)["位移 Rms"], {})

    def test_the_web_form_fields_are_named_th_technique_level(self):
        form = {
            "th|HDm|预警": ["30"],
            "th|HDm|停机": [""],
            "th|速度 RMS|正常": [" 2.8 "],
            "th|速度 RMS|预警": ["x"],
            "other": ["1"],
        }
        got = ui_settings.thresholds_from_form(form, ["HDm", "速度 RMS", "HDc"])
        self.assertEqual(
            got, {"HDm": {"预警": 30.0}, "速度 RMS": {"正常": 2.8}, "HDc": {}}
        )

    def test_the_levels_are_normal_warning_stop_in_that_order(self):
        self.assertEqual(ui_settings.LEVELS, ("正常", "预警", "停机"))


if __name__ == "__main__":
    unittest.main()
