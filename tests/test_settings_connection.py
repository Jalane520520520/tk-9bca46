import configparser
import os
import sys
import types
import unittest
from pathlib import Path
from unittest.mock import patch

from spm_report import config, secret
from spm_report.config import ReportConfig, Settings
from tests.settings_support import PW, tmp, write_bom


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
        with (
            patch.object(
                sys, "platform", "linux"
            ),  # Windows asks its registry (tests below)
            patch.object(Path, "home", return_value=home),
        ):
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


if __name__ == "__main__":
    unittest.main()
