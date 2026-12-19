import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from spm_report.config import server_string
from spm_report.sources.sql import DbError, SqlSource, friendly_error


class FriendlyTest(unittest.TestCase):
    def test_wrong_login(self):
        self.assertIn(
            "账号或密码错误",
            friendly_error(
                Exception("[28000] Login failed for user 'x' (18456)"),
                "h,1433",
                True,
            ),
        )

    def test_remote_unreachable(self):
        t = friendly_error(
            Exception(
                "('08001', '[08001] Named Pipes Provider: Could not open a connection (53)')"
            ),
            "10.0.0.5,1433",
            True,
        )
        self.assertIn("无法连接到主机 10.0.0.5,1433", t)
        self.assertIn("1433", t)
        self.assertNotIn("08001", t)

    def test_instance_not_found(self):
        t = friendly_error(Exception("08001 timeout"), "HOST\\SQL2", True)
        self.assertIn("未找到", t)
        self.assertIn("IP", t)

    def test_midway(self):
        t = friendly_error(
            Exception("08S01 Communication link failure"),
            "h,1433",
            True,
            midway=True,
        )
        self.assertIn("连接已中断，请重试", t)

    def test_no_local(self):
        self.assertIn(
            "选择「远端主机」",
            friendly_error(
                Exception("08001"), ".\\SQLEXPRESS", False, no_local=True
            ),
        )

    def test_driver_missing(self):
        self.assertIn(
            "驱动",
            friendly_error(
                Exception("[IM002] Data source name not found"), "h", True
            ),
        )

    def test_server_string(self):
        self.assertEqual(server_string("远端", "10.0.0.5", ""), "10.0.0.5,1433")
        self.assertEqual(
            server_string("远端", "10.0.0.5", "1500"), "10.0.0.5,1500"
        )
        self.assertEqual(
            server_string("远端", "HOST\\SQL2", "1433"), "HOST\\SQL2"
        )  # 实例名：端口交给 SQL Browser
        self.assertEqual(
            server_string("本机", ".\\SQLEXPRESS", ""), ".\\SQLEXPRESS"
        )


class _BadConn:
    def cursor(self):
        raise Exception("08S01 Communication link failure")

    def close(self):
        pass


class ReconnectTest(unittest.TestCase):
    def test_broken_connection_is_dropped_and_message_is_chinese(self):
        class S:
            server = "10.0.0.5,1433"
            mode = "远端"

        src = SqlSource(S(), {"machines": "SELECT 1"})
        src._conns["BONM"] = _BadConn()
        with self.assertRaises(DbError) as cm:
            src._run("BONM", "machines")
        self.assertIn("连接已中断，请重试", str(cm.exception))
        self.assertNotIn("BONM", src._conns)


if __name__ == "__main__":
    unittest.main()


class LoginWhenDbDownTest(unittest.TestCase):
    def test_login_ok_and_page_links_to_db_settings(self):
        import http.cookiejar
        import threading
        import urllib.parse
        import urllib.request

        from spm_report import auth, web, web_state
        from spm_report.sources.sql import DbError

        class Down:
            def list_databases(self):
                raise DbError(
                    "连不上主机 10.0.0.5,1433：请检查地址和端口 1433、主机防火墙是否放行、网络通不通"
                )

        import tempfile

        old_path = auth.USERS_PATH
        auth.USERS_PATH = Path(tempfile.mkdtemp()) / "users.json"
        self.addCleanup(lambda: setattr(auth, "USERS_PATH", old_path))
        auth.set_password("t20admin", "Pass#1234", role="admin")
        httpd = web.serve("csv", port=0, open_browser=False)
        web_state.STATE["source"] = Down()
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        base = f"http://127.0.0.1:{httpd.server_address[1]}"
        op = urllib.request.build_opener(
            urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar())
        )
        r = op.open(
            urllib.request.Request(
                base + "/login",
                data=urllib.parse.urlencode(
                    {"user": "t20admin", "password": "Pass#1234"}
                ).encode(),
            )
        )
        body = r.read().decode()
        self.assertEqual(r.status, 200)
        self.assertIn("连不上主机 10.0.0.5,1433", body)
        self.assertIn("/db", body)
        try:
            op.open(base + "/")
        except urllib.error.HTTPError as e:
            self.assertEqual(e.code, 503)
            self.assertIn("修改数据库连接", e.read().decode())
        httpd.shutdown()


class SharedConnectionTest(unittest.TestCase):
    def test_simultaneous_queries_take_turns(self):
        import threading
        import time

        class BusyConn:
            def __init__(self):
                self.busy = False
                self.closed = False

            def cursor(self):
                conn = self

                class C:
                    description = [("name",)]

                    def execute(self, sql, params=()):
                        if conn.busy:
                            raise RuntimeError(
                                "Connection is busy with results for another command"
                            )
                        conn.busy = True
                        time.sleep(0.05)

                    def fetchall(self):
                        return [("BONM",)]

                    def close(self):
                        conn.busy = False

                return C()

            def close(self):
                self.closed = True

        class S:
            server, mode, auth = "spmhost,1433", "远端", "sql"

        src = SqlSource(S(), {"q": "SELECT name FROM t"})
        conn = BusyConn()
        src._connect = lambda database: conn
        out, errs = [], []

        def go():
            try:
                out.append(src._run("BONM", "q"))
            except Exception as e:  # noqa: BLE001
                errs.append(str(e))

        ts = [threading.Thread(target=go) for _ in range(4)]
        for t in ts:
            t.start()
        for t in ts:
            t.join()
        self.assertEqual(errs, [])
        self.assertEqual(len(out), 4)
        self.assertFalse(conn.closed)


class ConnectionQuotingTest(unittest.TestCase):
    @staticmethod
    def read_back(text):
        out, i = {}, 0
        while i < len(text):  # noqa: PLR1702
            j = text.index("=", i)
            key, i = text[i:j], j + 1
            if text[i : i + 1] == "{":
                val, i = "", i + 1
                while True:
                    if text[i] == "}" and text[i + 1 : i + 2] == "}":
                        val, i = val + "}", i + 2
                    elif text[i] == "}":
                        i += 1
                        break
                    else:
                        val, i = val + text[i], i + 1
            else:
                k = text.find(";", i)
                val, i = (
                    text[i : k if k >= 0 else len(text)],
                    (k if k >= 0 else len(text)),
                )
            out[key] = val
            i += 1
        return out

    def connect_text(self, user, password):
        from unittest.mock import Mock, patch

        from spm_report.config import Settings

        driver = Mock()
        settings = Settings(
            server="localhost,1433",
            auth="sql",
            user=user,
            password=password,
            driver="ODBC Driver 18 for SQL Server",
        )
        with patch.dict(sys.modules, {"pyodbc": driver}):
            SqlSource(settings, {})._connect("BONM")
        return driver.connect.call_args[0][0]

    def test_user_and_password_survive_special_characters(self):
        for user, password in (
            ("sa", "test;123"),
            ("a;b", "x"),
            ("u", "a}b"),
            ("u", "{x"),
            ("u", "p;q}};{r"),
            ("u", " pad "),
            ("u", "a=b"),
            ("u", "100%#?"),
        ):
            with self.subTest(user=user, password=password):
                got = self.read_back(self.connect_text(user, password))
                self.assertEqual(
                    (got["UID"], got["PWD"], got["DATABASE"], got["SERVER"]),
                    (user, password, "BONM", "localhost,1433"),
                )

    def test_an_ordinary_login_is_written_as_before(self):
        text = self.connect_text("sa", "Plain-pass_1.2")
        self.assertIn(";UID=sa;PWD=Plain-pass_1.2;", text + ";")


class ConnectionLabelTest(unittest.TestCase):
    def test_custom_label_omitted_without_changing_connection_options(self):
        from unittest.mock import Mock, patch

        from spm_report.config import Settings

        for auth in ("sql", "windows"):
            with self.subTest(auth=auth):
                driver = Mock()
                settings = Settings(
                    server="localhost,1433",
                    auth=auth,
                    user="test-user",
                    password="test-password",
                    driver="ODBC Driver 18 for SQL Server",
                )
                with patch.dict(sys.modules, {"pyodbc": driver}):
                    SqlSource(settings, {})._connect("BONM")
                args, kwargs = driver.connect.call_args
                parts = args[0].split(";")
                self.assertFalse(
                    any(
                        p.upper().startswith(("APP=", "APPLICATION NAME="))
                        for p in parts
                    )
                )
                self.assertIn("ApplicationIntent=ReadOnly", parts)
                self.assertIn("DATABASE=BONM", parts)
                self.assertIn("SERVER=localhost,1433", parts)
                self.assertIn("TrustServerCertificate=yes", parts)
                if auth == "sql":
                    self.assertIn("UID=test-user", parts)
                    self.assertIn("PWD=test-password", parts)
                else:
                    self.assertIn("Trusted_Connection=yes", parts)
                self.assertEqual(kwargs, {"autocommit": True, "timeout": 10})


class ConnectionReset(unittest.TestCase):
    def test_reset_is_network_not_password(self):
        for raw in (
            "('08S01', '[08S01] [Microsoft][ODBC SQL Server Driver][DBNETLIB]ConnectionRead (recv()). (10054) (SQLDriverConnect)')",
            "('08S01', '[08S01] [Microsoft][ODBC SQL Server Driver]Communication link failure (0) (SQLExecDirectW)')",
            "('HY000', '[HY000] 远程主机强迫关闭了一个现有的连接。 (10054)')",
        ):
            t = friendly_error(Exception(raw), "spmhost,1433", True)
            self.assertIn("无法连接到主机 spmhost,1433", t, raw)
            self.assertNotIn("密码", t, raw)


class PortHint(unittest.TestCase):
    def test_hint_uses_entered_port(self):
        from spm_report.sources.sql_errors import port_hint

        self.assertIn("端口 1444（默认 1433）", port_hint("127.0.0.1,1444"))
        self.assertIn("端口 1433 和", port_hint("10.0.0.5"))


class ChineseWindowsErrors(unittest.TestCase):
    def test_windows_auth_over_ip_explained(self):
        from spm_report.sources.sql import friendly_error

        e = Exception(
            "('28000', '[28000] [Microsoft][ODBC Driver 18 for SQL Server][SQL Server]登录失败。该登录名来自不受信任的域，不能与集成身份验证一起使用。 (18452) (SQLDriverConnect)')"
        )
        m = friendly_error(e, "127.0.0.1,1433", True)
        self.assertIn("SQL 身份验证", m)
        self.assertNotIn("Microsoft", m)

    def test_chinese_login_failed_is_wrong_password(self):
        from spm_report.sources.sql import friendly_error

        e = Exception(
            "('28000', \"[28000] [Microsoft][ODBC Driver 18 for SQL Server][SQL Server]用户 'x' 登录失败。 (18456)\")"
        )
        self.assertEqual(
            friendly_error(e, "h", True), "登录失败：账号或密码错误"
        )

    def test_unknown_error_never_shows_raw_english(self):
        from spm_report.sources.sql import friendly_error

        m = friendly_error(
            Exception(
                "('42000', '[42000] [Microsoft][ODBC Driver 18 for SQL Server]something odd (999)')"
            ),
            "h",
            True,
        )
        self.assertNotIn("Microsoft", m)
        self.assertIn("999", m)


class RemoteWindowsAuth(unittest.TestCase):
    def test_anonymous_logon_on_remote_windows_auth(self):
        from spm_report.sources.sql import friendly_error

        e = Exception(
            "[28000] [SQL Server]用户 'NT AUTHORITY\\ANONYMOUS LOGON' 登录失败。 (18456)"
        )
        self.assertIn(
            "SQL 身份验证",
            friendly_error(e, "127.0.0.1,1433", True, auth="windows"),
        )

    def test_sql_auth_wrong_password_unchanged(self):
        from spm_report.sources.sql import friendly_error

        e = Exception("[28000] [SQL Server]用户 'x' 登录失败。 (18456)")
        self.assertEqual(
            friendly_error(e, "h", True, auth="sql"), "登录失败：账号或密码错误"
        )
