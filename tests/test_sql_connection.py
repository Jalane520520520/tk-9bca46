import sys
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from spm_report.sources import sql
from spm_report.sources.sql import (
    DbError,
    SqlSource,
    friendly_error,
    scan_local,
    test_connection,
)
from spm_report.sources.sql_errors import DbTarget, not_spm, port_hint
from tests.sql_support import FakePyodbc, remote_settings, use

test_connection.__test__ = False


class FriendlyErrors(unittest.TestCase):
    LOGIN = "登录失败：账号或密码错误"
    WINDOWS_AUTH = "连接远端主机时，请使用「SQL 身份验证」"
    DRIVER = "未安装数据库驱动（ODBC Driver 18 for SQL Server），请联系供应商"

    def say(self, text, server="10.0.0.5,1433", remote=True, auth="", **kw):
        return friendly_error(
            Exception(text), DbTarget(server, remote, auth), **kw
        )

    def test_windows_login_over_an_address_asks_for_sql_authentication(self):
        for text in ("(18452)", "来自不受信任的域", "Untrusted Domain"):
            with self.subTest(text=text):
                self.assertEqual(
                    self.say(text, remote=False), self.WINDOWS_AUTH
                )
        for text in ("(18456)", "登录失败", "Login failed for user"):
            with self.subTest(text=text):
                self.assertEqual(
                    self.say(text, auth="windows"), self.WINDOWS_AUTH
                )
                self.assertEqual(self.say(text, auth="sql"), self.LOGIN)
                self.assertEqual(
                    self.say(text, auth="windows", remote=False), self.LOGIN
                )

    def test_wrong_account_or_password(self):
        for text in ("LOGIN FAILED for user x", "error 18456", "登录失败。"):
            with self.subTest(text=text):
                self.assertEqual(self.say(text), self.LOGIN)

    def test_local_server_not_installed_and_connection_cut_midway(self):
        self.assertEqual(
            self.say("whatever", ".\\SQLEXPRESS", False, no_local=True),
            "本机未安装 SQL Server，请选择「远端主机」",
        )
        self.assertEqual(
            self.say("whatever", midway=True), "连接已中断，请重试"
        )
        self.assertEqual(self.say("login failed", midway=True), self.LOGIN)

    def test_named_instance_not_found_by_each_symptom(self):
        want = "未找到 HOST\\SQL2，请改为填写服务器 IP 地址和端口（如 192.168.1.10,1433）"
        for text in (
            "08001",
            "Instance not found",
            "Login timeout",
            "Unable to complete login",
            "Could not open a connection",
            "Named Pipes Provider",
            "Error locating server",
        ):
            with self.subTest(text=text):
                self.assertEqual(self.say(text, "HOST\\SQL2"), want)
        self.assertEqual(
            self.say("something else (4060)", "HOST\\SQL2"),
            "连接失败，请检查服务器地址、账号和密码（错误号 4060）",
        )

    def test_missing_driver(self):
        for text in ("[IM002] no driver", "Data source name not found"):
            with self.subTest(text=text):
                self.assertEqual(self.say(text), self.DRIVER)

    def test_host_unreachable_by_each_symptom(self):
        for text in (
            "08001",
            "timeout expired",
            "HYT00",
            "(10060)",
            "(10061)",
            "Could not open it",
            "(10054)",
            "08S01",
            "Communication link failure",
            "connection was Forcibly Closed",
            "远程主机强迫关闭了连接",
        ):
            with self.subTest(text=text):
                self.assertEqual(
                    self.say(text),
                    "无法连接到主机 10.0.0.5,1433：请检查服务器地址、端口 1433 和防火墙设置",
                )
                self.assertEqual(
                    self.say(text, ".", False),
                    "无法连接到本机数据库 .，请启动 SQL Server 服务",
                )

    def test_anything_else_says_so_and_gives_the_last_error_number(self):
        self.assertEqual(
            self.say("boom"), "连接失败，请检查服务器地址、账号和密码"
        )
        self.assertEqual(
            self.say("a (111) b (22222) c (123456) d (333)"),
            "连接失败，请检查服务器地址、账号和密码（错误号 333）",
        )
        self.assertEqual(
            self.say("only (12) here"), "连接失败，请检查服务器地址、账号和密码"
        )


class PortHint(unittest.TestCase):
    def test_the_port_after_the_last_comma_is_named(self):
        self.assertEqual(
            port_hint("10.0.0.5"), "请检查服务器地址、端口 1433 和防火墙设置"
        )
        self.assertEqual(
            port_hint("10.0.0.5,1433"),
            "请检查服务器地址、端口 1433 和防火墙设置",
        )
        self.assertEqual(
            port_hint("10.0.0.5, 1444 ").replace(" ", ""),
            "请检查服务器地址、端口1444（默认1433）和防火墙设置",
        )
        self.assertEqual(
            port_hint("a,b,1500").replace(" ", ""),
            "请检查服务器地址、端口1500（默认1433）和防火墙设置",
        )


class NotSpmDatabase(unittest.TestCase):
    def test_missing_table_and_no_access_are_told_apart(self):
        self.assertEqual(
            not_spm(Exception("Invalid object name 'MPKT'")), (True, False)
        )
        self.assertEqual(
            not_spm(Exception("对象名 'MPKT' 无效")), (True, False)
        )
        self.assertEqual(
            not_spm(
                Exception("The server principal is not able to access (4060)")
            ),
            (False, True),
        )
        self.assertEqual(
            not_spm(
                Exception('Cannot open database "x" requested by the login')
            ),
            (False, True),
        )
        self.assertEqual(not_spm(Exception("timeout")), (False, False))


class DriverChoice(unittest.TestCase):
    def driver_in_connection_string(self, installed):
        fake = FakePyodbc(drivers=installed)
        with use(fake):
            SqlSource(
                remote_settings(driver="auto"), {"databases": "SELECT 1"}
            ).list_databases()
        return fake.connects[0][0].split(";", 1)[0]

    def test_newest_installed_driver_wins(self):
        self.assertEqual(
            self.driver_in_connection_string(
                [
                    "SQL Server",
                    "ODBC Driver 17 for SQL Server",
                    "ODBC Driver 18 for SQL Server",
                ]
            ),
            "DRIVER={ODBC Driver 18 for SQL Server}",
        )
        self.assertEqual(
            self.driver_in_connection_string(
                ["SQL Server", "ODBC Driver 17 for SQL Server"]
            ),
            "DRIVER={ODBC Driver 17 for SQL Server}",
        )
        self.assertEqual(
            self.driver_in_connection_string(["SQL Server"]),
            "DRIVER={SQL Server}",
        )

    def test_no_driver_says_to_call_the_supplier(self):
        with self.assertRaises(DbError) as cm:
            self.driver_in_connection_string(["Other"])
        self.assertEqual(
            str(cm.exception),
            "未安装数据库驱动（ODBC Driver 18 for SQL Server），请联系供应商",
        )


class Connecting(unittest.TestCase):
    def connect_error(self, error, **settings):
        fake = FakePyodbc(connect_error=Exception(error))
        with (
            use(fake),
            patch.object(sql, "scan_local", return_value=[".\\SQLEXPRESS"]),
        ):
            with self.assertRaises(DbError) as cm:
                SqlSource(remote_settings(**settings), {})._connect("BONM")
        return cm.exception

    def test_driver_is_looked_up_when_empty_or_auto_and_taken_literally_otherwise(
        self,
    ):
        for chosen in ("", "auto"):
            fake = FakePyodbc(drivers=["ODBC Driver 17 for SQL Server"])
            with use(fake):
                SqlSource(remote_settings(driver=chosen), {})._connect("BONM")
            self.assertTrue(
                fake.connects[0][0].startswith(
                    "DRIVER={ODBC Driver 17 for SQL Server};"
                ),
                chosen,
            )
            self.assertNotIn("TrustServerCertificate=yes", fake.connects[0][0])
        fake = FakePyodbc(drivers=["ODBC Driver 17 for SQL Server"])
        with use(fake):
            SqlSource(
                remote_settings(driver="ODBC Driver 18 for SQL Server"), {}
            )._connect("BONM")
        self.assertTrue(
            fake.connects[0][0].startswith(
                "DRIVER={ODBC Driver 18 for SQL Server};"
            )
        )
        self.assertIn("TrustServerCertificate=yes", fake.connects[0][0])

    def test_one_connection_per_database_is_reused(self):
        fake = FakePyodbc()
        with use(fake):
            src = SqlSource(remote_settings(), {})
            first = src._connect("BONM")
            self.assertIs(src._connect("BONM"), first)
            self.assertIsNot(src._connect("CNTV"), first)
        self.assertEqual(len(fake.connects), 2)

    def test_remote_is_decided_by_mode_then_by_a_comma_then_by_a_name_not_starting_with_a_dot(
        self,
    ):
        reach = "无法连接到主机 {}：请检查服务器地址、端口 {} 和防火墙设置"
        local = "无法连接到本机数据库 {}，请启动 SQL Server 服务"
        cases = [
            ("远端", "SPM-PC", reach.format("SPM-PC", "1433")),
            ("远端", ".", reach.format(".", "1433")),
            (
                "本机",
                "10.0.0.5,1500",
                reach.format("10.0.0.5,1500", "1500（默认 1433）"),
            ),
            ("", "SPM-PC", reach.format("SPM-PC", "1433")),
            ("", ".", local.format(".")),
            ("本机", "SPM-PC", local.format("SPM-PC")),
            ("本机", ".", local.format(".")),
        ]
        for mode, server, want in cases:
            with self.subTest(mode=mode, server=server):
                self.assertEqual(
                    str(self.connect_error("08001", mode=mode, server=server)),
                    want,
                )

    def test_this_computer_without_sql_server_is_told_to_pick_the_remote_host(
        self,
    ):
        fake = FakePyodbc(connect_error=Exception("08001"))
        with use(fake), patch.object(sql, "scan_local", return_value=[]):
            with self.assertRaises(DbError) as cm:
                SqlSource(
                    remote_settings(mode="本机", server=".\\SQLEXPRESS"), {}
                )._connect("BONM")
        self.assertEqual(
            str(cm.exception), "本机未安装 SQL Server，请选择「远端主机」"
        )
        with use(fake), patch.object(sql, "scan_local", return_value=[]):
            with self.assertRaises(DbError) as cm:
                SqlSource(remote_settings(mode="远端"), {})._connect("BONM")
        self.assertIn("无法连接到主机", str(cm.exception))

    def test_windows_login_against_a_remote_host_asks_for_sql_authentication(
        self,
    ):
        err = self.connect_error("Login failed (18456)", auth="windows")
        self.assertEqual(str(err), "连接远端主机时，请使用「SQL 身份验证」")

    def test_the_error_tells_whether_the_database_is_not_an_spm_one(self):
        err = self.connect_error("Invalid object name 'MPKT'")
        self.assertEqual((err.no_table, err.no_access), (True, False))
        err = self.connect_error(
            "Cannot open database requested by the login (4060)"
        )
        self.assertEqual((err.no_table, err.no_access), (False, True))
        err = self.connect_error("08001")
        self.assertEqual((err.no_table, err.no_access), (False, False))


class TestingTheConnection(unittest.TestCase):
    def test_a_working_connection_lists_the_user_databases_read_from_master(
        self,
    ):
        wanted = (
            "SELECT name FROM sys.databases WHERE database_id > 4 ORDER BY name"
        )
        fake = FakePyodbc({wanted: (["name"], [("BONM",), ("CNTV",)])})
        with use(fake):
            self.assertEqual(
                test_connection(remote_settings()), ["BONM", "CNTV"]
            )
        self.assertEqual(
            [(entry[0], entry[1]) for entry in fake.log], [("master", wanted)]
        )
        self.assertTrue(all(c.closed for c in fake.conns))

    def test_a_missing_driver_module_says_to_reinstall(self):
        with patch.dict(sys.modules, {"pyodbc": None}):
            with self.assertRaises(RuntimeError) as cm:
                test_connection(remote_settings())
        self.assertEqual(
            str(cm.exception), "本机缺少数据库组件（pyodbc），请重新安装软件"
        )

    def test_a_refusal_is_reported_in_plain_chinese(self):
        fake = FakePyodbc(connect_error=Exception("Login failed (18456)"))
        with use(fake):
            with self.assertRaises(RuntimeError) as cm:
                test_connection(remote_settings())
        self.assertEqual(str(cm.exception), "登录失败：账号或密码错误")

    def test_a_cut_during_the_test_is_a_failure_to_connect_and_names_the_port_entered(
        self,
    ):
        fake = FakePyodbc(
            {
                "SELECT name FROM sys.databases WHERE database_id > 4 ORDER BY name": Exception(
                    "08S01 link failure"
                )
            }
        )
        with use(fake):
            with self.assertRaises(RuntimeError) as cm:
                test_connection(remote_settings(server="10.0.0.5,1444"))
        self.assertEqual(
            str(cm.exception).replace(" ", ""),
            "无法连接到主机10.0.0.5,1444：请检查服务器地址、端口1444（默认1433）和防火墙设置",
        )


class LocalInstances(unittest.TestCase):
    def registry(self, names_by_view, missing=()):
        calls = []

        class Key:
            def __init__(self, names):
                self.names = names

        def open_key(hive, path, reserved, access):
            calls.append((hive, path, reserved, access))
            view = access & ~0x20019
            if view in missing:
                raise OSError("not there")
            return Key(names_by_view[view])

        def enum_value(key, i):
            if i >= len(key.names):
                raise OSError("no more")
            return (key.names[i], "x", 1)

        module = SimpleNamespace(
            KEY_WOW64_64KEY=0x100,
            KEY_WOW64_32KEY=0x200,
            KEY_READ=0x20019,
            HKEY_LOCAL_MACHINE="HKLM",
            OpenKey=open_key,
            EnumValue=enum_value,
        )
        return module, calls

    def test_default_instance_is_a_dot_and_named_ones_follow_the_backslash_without_repeats(
        self,
    ):
        module, calls = self.registry(
            {
                0x100: ["MSSQLSERVER", "SQLEXPRESS"],
                0x200: ["SQLEXPRESS", "SPM2"],
            }
        )
        with patch.dict(sys.modules, {"winreg": module}):
            self.assertEqual(scan_local(), [".", ".\\SQLEXPRESS", ".\\SPM2"])
        self.assertEqual(
            calls,
            [
                (
                    "HKLM",
                    "SOFTWARE\\Microsoft\\Microsoft SQL Server\\Instance Names\\SQL",
                    0,
                    0x20019 | 0x100,
                ),
                (
                    "HKLM",
                    "SOFTWARE\\Microsoft\\Microsoft SQL Server\\Instance Names\\SQL",
                    0,
                    0x20019 | 0x200,
                ),
            ],
        )

    def test_a_view_without_the_key_is_skipped(self):
        module, _ = self.registry({0x200: ["SPM2"]}, missing=(0x100,))
        with patch.dict(sys.modules, {"winreg": module}):
            self.assertEqual(scan_local(), [".\\SPM2"])

    def test_not_windows_means_no_instances(self):
        with patch.dict(sys.modules, {"winreg": None}):
            self.assertEqual(scan_local(), [])


if __name__ == "__main__":
    unittest.main()
