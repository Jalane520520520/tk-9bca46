import sys
import unittest
from datetime import datetime
from types import SimpleNamespace
from unittest.mock import patch

from spm_report import decode
from spm_report.config import Settings
from spm_report.model import Machine, Reading
from spm_report.sources import sql
from spm_report.sources.sql import (
    DbError,
    ReadOnlyViolation,
    SqlSource,
    _not_spm,
    _pick_driver,
    _port_hint,
    check_read_only,
    friendly_error,
    scan_local,
    test_connection,
)
from tests.records import record

test_connection.__test__ = False


class FakeConn:
    def __init__(self, driver, database):
        self.driver, self.database, self.closed = driver, database, False

    def cursor(self):
        return FakeCursor(self)

    def close(self):
        self.closed = True


class FakeCursor:
    def __init__(self, conn):
        self.conn, self.description, self.rows = conn, [], []

    def execute(self, query, params=()):
        self.conn.driver.log.append((self.conn.database, query, params))
        answer = self.conn.driver.answers.get(
            (self.conn.database, query), self.conn.driver.answers.get(query)
        )
        if isinstance(answer, Exception):
            raise answer
        cols, self.rows = answer if answer is not None else ([], [])
        self.description = [(c,) for c in cols]
        return self

    def fetchall(self):
        return list(self.rows)

    def fetchone(self):
        return self.rows[0] if self.rows else None

    def close(self):
        pass


class FakePyodbc:
    def __init__(self, answers=None, drivers=(), connect_error=None):
        self.answers, self._drivers, self.connect_error = (
            answers or {},
            list(drivers),
            connect_error,
        )
        self.log, self.connects, self.conns = [], [], []

    def drivers(self):
        return list(self._drivers)

    def connect(self, text, autocommit=None, timeout=None):
        self.connects.append((text, autocommit, timeout))
        if self.connect_error:
            raise self.connect_error
        database = dict(p.split("=", 1) for p in text.split(";"))["DATABASE"]
        conn = FakeConn(self, database)
        self.conns.append(conn)
        return conn


def remote_settings(**kw):
    base = dict(
        server="10.0.0.5,1433",
        auth="sql",
        user="test-user",
        password="test-password",
        driver="Test Driver",
        mode="远端",
    )
    base.update(kw)
    return Settings(**base)


def use(fake):
    return patch.dict(sys.modules, {"pyodbc": fake})


class FriendlyErrors(unittest.TestCase):
    LOGIN = "登录失败：账号或密码错误"
    WINDOWS_AUTH = "连接远端主机时，请使用「SQL 身份验证」"
    DRIVER = "未安装数据库驱动（ODBC Driver 18 for SQL Server），请联系供应商"

    def say(self, text, server="10.0.0.5,1433", remote=True, **kw):
        return friendly_error(Exception(text), server, remote, **kw)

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
            _port_hint("10.0.0.5"), "请检查服务器地址、端口 1433 和防火墙设置"
        )
        self.assertEqual(
            _port_hint("10.0.0.5,1433"),
            "请检查服务器地址、端口 1433 和防火墙设置",
        )
        self.assertEqual(
            _port_hint("10.0.0.5, 1444 ").replace(" ", ""),
            "请检查服务器地址、端口1444（默认1433）和防火墙设置",
        )
        self.assertEqual(
            _port_hint("a,b,1500").replace(" ", ""),
            "请检查服务器地址、端口1500（默认1433）和防火墙设置",
        )


class NotSpmDatabase(unittest.TestCase):
    def test_missing_table_and_no_access_are_told_apart(self):
        self.assertEqual(
            _not_spm(Exception("Invalid object name 'MPKT'")), (True, False)
        )
        self.assertEqual(
            _not_spm(Exception("对象名 'MPKT' 无效")), (True, False)
        )
        self.assertEqual(
            _not_spm(
                Exception("The server principal is not able to access (4060)")
            ),
            (False, True),
        )
        self.assertEqual(
            _not_spm(
                Exception('Cannot open database "x" requested by the login')
            ),
            (False, True),
        )
        self.assertEqual(_not_spm(Exception("timeout")), (False, False))


class ReadOnlyRules(unittest.TestCase):
    def refused(self, query):
        with self.assertRaises(ReadOnlyViolation) as cm:
            check_read_only(query)
        return str(cm.exception)

    def test_each_refusal_says_why(self):
        self.assertEqual(self.refused(""), "查询是空的")
        self.assertEqual(self.refused("-- nothing\n/* here */"), "查询是空的")
        self.assertEqual(
            self.refused("SELECT 1; SELECT 2"), "一次只能有一条语句"
        )
        self.assertEqual(self.refused("SELECT 1;X"), "一次只能有一条语句")
        self.assertEqual(
            self.refused("UPDATE t SET a = 1"), "只允许 SELECT / WITH 查询"
        )
        self.assertEqual(
            self.refused("select * into x from t"),
            "查询里有不允许的关键字：into",
        )
        self.assertEqual(
            self.refused("SELECT 1 FROM t WHERE x = sp_who"),
            "查询里有不允许的关键字：sp_who",
        )

    def test_comments_do_not_count_as_text_and_do_not_glue_words_together(self):
        self.assertEqual(
            check_read_only("SELECT 1 /* multi\nline DROP; DELETE\n*/ FROM t"),
            "SELECT 1 /* multi\nline DROP; DELETE\n*/ FROM t",
        )
        self.assertEqual(check_read_only("SELECT/*x*/1"), "SELECT/*x*/1")
        self.assertEqual(
            check_read_only("WITH/*x*/r AS (SELECT 1) SELECT * FROM r"),
            "WITH/*x*/r AS (SELECT 1) SELECT * FROM r",
        )
        self.assertEqual(
            check_read_only("SELECT 1 -- DROP"), "SELECT 1 -- DROP"
        )
        self.assertEqual(
            check_read_only("SELECT 'it''s; DROP' AS s;"),
            "SELECT 'it''s; DROP' AS s;",
        )


class DriverChoice(unittest.TestCase):
    def test_newest_installed_driver_wins(self):
        every = FakePyodbc(
            drivers=[
                "SQL Server",
                "ODBC Driver 17 for SQL Server",
                "ODBC Driver 18 for SQL Server",
            ]
        )
        self.assertEqual(_pick_driver(every), "ODBC Driver 18 for SQL Server")
        self.assertEqual(
            _pick_driver(
                FakePyodbc(
                    drivers=["SQL Server", "ODBC Driver 17 for SQL Server"]
                )
            ),
            "ODBC Driver 17 for SQL Server",
        )
        self.assertEqual(
            _pick_driver(FakePyodbc(drivers=["SQL Server"])), "SQL Server"
        )

    def test_no_driver_says_to_call_the_supplier(self):
        with self.assertRaises(DbError) as cm:
            _pick_driver(FakePyodbc(drivers=["Other"]))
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


class RunningQueries(unittest.TestCase):
    def test_the_named_query_runs_with_its_parameters_on_the_chosen_database(
        self,
    ):
        fake = FakePyodbc(
            {"SELECT a FROM t WHERE m = ?": (["a", "b"], [(1, "x"), (2, "y")])}
        )
        with use(fake):
            src = SqlSource(
                remote_settings(),
                {
                    "q": "SELECT a FROM t WHERE m = ?",
                    "r": "SELECT a FROM t WHERE m = ?",
                },
            )
            self.assertEqual(
                src._run("BONM", "q", ("M-1",)),
                [{"a": 1, "b": "x"}, {"a": 2, "b": "y"}],
            )
            src._run("CNTV", "r")
        self.assertEqual(
            fake.log,
            [
                ("BONM", "SELECT a FROM t WHERE m = ?", ("M-1",)),
                ("CNTV", "SELECT a FROM t WHERE m = ?", ()),
            ],
        )

    def test_a_query_that_is_not_in_the_file_is_an_empty_query_not_a_crash(
        self,
    ):
        with use(FakePyodbc()):
            with self.assertRaises(ReadOnlyViolation) as cm:
                SqlSource(remote_settings(), {})._run("BONM", "missing")
        self.assertEqual(str(cm.exception), "查询是空的")

    def test_a_write_in_queries_sql_is_refused_before_it_reaches_the_database(
        self,
    ):
        fake = FakePyodbc()
        with use(fake):
            with self.assertRaises(ReadOnlyViolation):
                SqlSource(remote_settings(), {"q": "DELETE FROM t"})._run(
                    "BONM", "q"
                )
        self.assertEqual((fake.log, fake.connects), ([], []))

    def broken(self, error, server="10.0.0.5,1433"):
        conn = FakeConn(FakePyodbc({"SELECT 1": Exception(error)}), "BONM")
        src = SqlSource(remote_settings(server=server), {"q": "SELECT 1"})
        src._connect = lambda database: conn
        src._cache[("x", "y")] = (0, [])
        with self.assertRaises(DbError) as cm:
            src._run("BONM", "q")
        return src, conn, cm.exception

    def test_a_broken_connection_is_closed_dropped_and_the_cache_forgotten(
        self,
    ):
        src, conn, err = self.broken("08S01 Communication link failure")
        self.assertEqual(str(err), "连接已中断，请重试")
        self.assertTrue(conn.closed)
        self.assertEqual(src._cache, {})

    def test_wrong_login_midway_is_still_called_a_wrong_login(self):
        _, _, err = self.broken("Login failed for user (18456)")
        self.assertEqual(str(err), "登录失败：账号或密码错误")

    def test_midway_error_says_whether_it_was_not_an_spm_database(self):
        _, _, err = self.broken("Invalid object name 'MPKT'")
        self.assertEqual((err.no_table, err.no_access), (True, False))
        _, _, err = self.broken("Cannot open database (4060)")
        self.assertEqual((err.no_table, err.no_access), (False, True))

    def test_a_connection_that_cannot_even_close_does_not_hide_the_message(
        self,
    ):
        class Stubborn(FakeConn):
            def close(self):
                raise OSError("already gone")

        conn = Stubborn(FakePyodbc({"SELECT 1": Exception("boom")}), "BONM")
        src = SqlSource(remote_settings(), {"q": "SELECT 1"})
        src._connect = lambda database: conn
        with self.assertRaises(DbError) as cm:
            src._run("BONM", "q")
        self.assertEqual(str(cm.exception), "连接已中断，请重试")


class ListingDatabasesAndMachines(unittest.TestCase):
    def test_databases_chosen_in_the_settings_are_listed_as_they_are(self):
        src = SqlSource(remote_settings(databases=["B", "A"]), {})
        listed = src.list_databases()
        self.assertEqual(listed, ["B", "A"])
        listed.append("C")
        self.assertEqual(src.settings.databases, ["B", "A"])

    def test_without_a_choice_the_server_is_asked_on_master(self):
        fake = FakePyodbc(
            {
                "SELECT name FROM sys.databases": (
                    ["name"],
                    [("BONM",), ("CNTV",)],
                )
            }
        )
        with use(fake):
            self.assertEqual(
                SqlSource(
                    remote_settings(),
                    {"databases": "SELECT name FROM sys.databases"},
                ).list_databases(),
                ["BONM", "CNTV"],
            )
        self.assertEqual([entry[0] for entry in fake.log], ["master"])

    def test_machines_come_with_number_name_and_group(self):
        fake = FakePyodbc(
            {
                "SELECT m": (
                    ["machine_no", "machine_name", "machine_group"],
                    [
                        ("YM-7001", "主齿轮箱", "一号线"),
                        (7, None, None),
                        ("P-2", "泵", ""),
                    ],
                )
            }
        )
        with use(fake):
            machines = SqlSource(
                remote_settings(), {"machines": "SELECT m"}
            ).list_machines("BONM")
        self.assertEqual(
            machines,
            [
                Machine("YM-7001", "YM-7001", "主齿轮箱", "一号线"),
                Machine("7", "7", "", ""),
                Machine("P-2", "P-2", "泵", ""),
            ],
        )
        self.assertEqual(fake.log[0][0], "BONM")

    def test_a_query_without_a_group_column_gives_no_groups(self):
        fake = FakePyodbc(
            {"SELECT m": (["machine_no", "machine_name"], [("A", "甲")])}
        )
        with use(fake):
            machines = SqlSource(
                remote_settings(), {"machines": "SELECT m"}
            ).list_machines("BONM")
        self.assertEqual(machines, [Machine("A", "A", "甲", "")])

    def test_technique_names_the_most_used_name_per_number(self):
        fake = FakePyodbc(
            {
                "SELECT t": (
                    ["assignment", "tech_name"],
                    [
                        ("1", " 甲 "),
                        ("1", "乙"),
                        ("2", "丙"),
                        (1, "乙"),
                        (1, "甲"),
                        (1, "乙"),
                    ],
                )
            }
        )
        with use(fake):
            self.assertEqual(
                SqlSource(
                    remote_settings(), {"techniques": "SELECT t"}
                ).techniques("BONM"),
                {1: "乙", 2: "丙"},
            )


class Readings(unittest.TestCase):
    T1, T2 = datetime(2026, 8, 11, 14, 35, 3), datetime(2026, 8, 12, 9, 0, 0)

    def source(self, fake):
        queries = {"points": "SELECT p", "measurements": "SELECT m"}
        return SqlSource(remote_settings(), queries)

    def fake(self, measurements):
        return FakePyodbc(
            {
                "SELECT p": (
                    ["point_id", "point_no", "point_name"],
                    [
                        (1, "A-01", "高速轴"),
                        ("2", "A-02", None),
                        (3, "A-03", "没测过"),
                    ],
                ),
                "SELECT m": (
                    [
                        "point_id",
                        "symcache",
                        "tech_name",
                        "measured_at",
                        "assignment",
                    ],
                    [row + (1,) for row in measurements],
                ),
            }
        )

    def shock(self, tech="HDm/HDc"):
        return record(decode.SHOCK, tech, {"RPM": 745, "HDm": 30, "HDc": 20}, 1)

    def test_one_reading_per_value_with_point_name_unit_and_time_and_a_blank_row_for_unmeasured_points(
        self,
    ):
        fake = self.fake(
            [
                (1, self.shock(), "HDm/HDc", self.T1),
                (2, self.shock(), None, self.T2),
                (2, self.shock(), "HDm/HDc", self.T2),
            ]
        )
        with use(fake):
            rows = self.source(fake).readings(
                "BONM", Machine("M1", "YM-7001", "主齿轮箱")
            )
        self.assertEqual(
            rows,
            [
                Reading(
                    "A-01",
                    "高速轴",
                    "HDm",
                    30.0,
                    "HDn",
                    self.T1,
                    setup="HDm/HDc",
                ),
                Reading(
                    "A-01",
                    "高速轴",
                    "HDc",
                    20.0,
                    "HDn",
                    self.T1,
                    setup="HDm/HDc",
                ),
                Reading(
                    "A-02", "", "HDm", 30.0, "HDn", self.T2, setup="测量技术 1"
                ),
                Reading(
                    "A-02", "", "HDc", 20.0, "HDn", self.T2, setup="测量技术 1"
                ),
                Reading(
                    "A-02", "", "HDm", 30.0, "HDn", self.T2, setup="HDm/HDc"
                ),
                Reading(
                    "A-02", "", "HDc", 20.0, "HDn", self.T2, setup="HDm/HDc"
                ),
                Reading("A-03", "没测过", "", None, "", None),
            ],
        )
        self.assertEqual(
            [entry[2] for entry in fake.log], [("YM-7001",), ("YM-7001",)]
        )
        self.assertEqual({entry[0] for entry in fake.log}, {"BONM"})

    def test_a_record_that_cannot_be_read_still_leaves_the_point_visible(self):
        fake = self.fake([(1, b"\x00", "HDm/HDc", self.T1)])
        with use(fake):
            rows = self.source(fake).readings(
                "BONM", Machine("M1", "YM-7001", "x")
            )
        self.assertEqual(
            [
                (r.point_no, r.technique, r.value)
                for r in rows
                if r.point_no == "A-01"
            ],
            [("A-01", "HDm", None), ("A-01", "HDc", None)],
        )

    def test_the_technique_name_of_the_row_decides_which_values_are_read(self):
        accel = record(decode.VIBRATION, "x", {"RPM": 745, "加速度Rms": 7.5}, 3)
        fake = self.fake(
            [
                (1, accel, "振动加速度 5000Hz", self.T1),
                (2, accel, "振动速度 1000Hz", self.T1),
            ]
        )
        with use(fake):
            rows = self.source(fake).readings(
                "BONM", Machine("M1", "YM-7001", "x")
            )
        by_point = {}
        for r in rows:
            by_point.setdefault(r.point_no, []).append(r.technique)
        self.assertEqual(
            by_point["A-01"],
            [
                "位移 Rms（加速度）",
                "速度 RMS（加速度）",
                "加速度 Rms（加速度）",
                "峰值（加速度）",
                "峰峰值（加速度）",
            ],
        )
        self.assertEqual(
            by_point["A-02"],
            ["位移 Rms", "速度 RMS", "加速度 Rms", "速度峰值", "速度峰峰值"],
        )

    def test_the_same_machine_within_twenty_seconds_is_not_read_from_the_database_again(
        self,
    ):
        fake = self.fake([(1, self.shock(), "HDm/HDc", self.T1)])
        now = [1000.0]
        with (
            use(fake),
            patch.object(sql, "time", SimpleNamespace(time=lambda: now[0])),
        ):
            src = self.source(fake)
            machine = Machine("M1", "YM-7001", "x")
            first = src.readings("BONM", machine)
            first.append("changed by the caller")
            now[0] += 19.9
            again = src.readings("BONM", machine)
            self.assertEqual(len(fake.log), 2)
            self.assertEqual(len(again), len(first) - 1)
            src.readings("BONM", Machine("M2", "PG-7006", "y"))
            self.assertEqual(len(fake.log), 4)
            src.readings("OTHER", machine)
            self.assertEqual(len(fake.log), 6)
            now[0] += 0.2
            src.readings("BONM", machine)
            self.assertEqual(len(fake.log), 8)


class Catalog(unittest.TestCase):
    def fake(self):
        shock = record(
            decode.SHOCK, "HDm/HDc", {"RPM": 745, "HDm": 30, "HDc": 20}, 1
        )
        return FakePyodbc(
            {
                "SELECT t": (["assignment", "tech_name"], [(1, "HDm/HDc")]),
                "SELECT c": (
                    ["assignment", "tech_name", "symcache"],
                    [(1, "HDm/HDc", shock)],
                ),
            }
        )

    def test_the_catalog_is_built_from_the_technique_list_and_the_newest_records_of_that_database(
        self,
    ):
        fake = self.fake()
        with use(fake):
            groups = SqlSource(
                remote_settings(),
                {"techniques": "SELECT t", "measurement_catalog": "SELECT c"},
            ).measurement_catalog("BONM")
        self.assertEqual(
            [
                (g["assignment"], g["name"], [v["label"] for v in g["values"]])
                for g in groups
            ],
            [(1, "HDm/HDc", ["HDm", "HDc"])],
        )
        self.assertEqual([entry[0] for entry in fake.log], ["BONM", "BONM"])

    def test_each_database_has_its_own_catalog_and_it_is_remembered_for_twenty_seconds(
        self,
    ):
        fake = self.fake()
        now = [500.0]
        with (
            use(fake),
            patch.object(sql, "time", SimpleNamespace(time=lambda: now[0])),
        ):
            src = SqlSource(
                remote_settings(),
                {"techniques": "SELECT t", "measurement_catalog": "SELECT c"},
            )
            first = src.measurement_catalog("BONM")
            self.assertEqual(len(fake.log), 2)
            now[0] += 5
            self.assertIs(src.measurement_catalog("BONM"), first)
            self.assertEqual(len(fake.log), 2)
            src.measurement_catalog("CNTV")
            self.assertEqual(len(fake.log), 4)
            now[0] += 21
            src.measurement_catalog("BONM")
            self.assertEqual(len(fake.log), 6)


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


class CheckReport(unittest.TestCase):
    def test_check_lists_the_version_and_the_row_counts_and_reports_a_failing_query_as_text(
        self,
    ):
        class Versioned(FakeCursor):
            def execute(self, query, params=()):
                if query == "SELECT @@VERSION":
                    self.rows = [("Microsoft SQL Server 2022\nCopyright",)]
                    return self
                return super().execute(query, params)

        fake = FakePyodbc(
            {
                "SELECT d": (["name"], [("A",), ("B",)]),
                "SELECT m": Exception("kaput"),
            }
        )
        with use(fake):
            src = SqlSource(
                remote_settings(),
                {"databases": "SELECT d", "machines": "SELECT m"},
            )
            src._connect = lambda database: SimpleNamespace(
                cursor=lambda: Versioned(FakeConn(fake, database)),
                close=lambda: None,
            )
            lines = src.check("BONM")
        self.assertEqual(
            lines[:2],
            ["连接成功：Microsoft SQL Server 2022", "databases：2 行"],
        )
        self.assertTrue(lines[2].startswith("machines：出错 "))
        self.assertEqual(len(lines), 3)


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
