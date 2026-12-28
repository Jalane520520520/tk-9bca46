import importlib.util
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock


class TrialAccountTest(unittest.TestCase):
    def test_expiry_clock_and_reinstall(self):
        import datetime as dt

        from spm_report import auth

        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "users.json"
            self.assertTrue(auth.init_admin(path=p))
            auth.add_trial("试用", "Try-123456", 3, path=p)
            u = auth.load(p)["users"]["试用"]
            self.assertEqual(auth.trial_left(u), dt.timedelta(days=3))
            t0 = dt.datetime(2026, 10, 15, 9, 0)
            self.assertEqual(auth.check_access("试用", t0, p, first=True), "")
            self.assertEqual(
                auth.check_access(
                    "试用", t0 + dt.timedelta(days=2, hours=23), p
                ),
                "",
            )
            self.assertIn(
                "试用期已结束",
                auth.check_access(
                    "试用", t0 + dt.timedelta(days=3, minutes=1), p
                ),
            )
            self.assertIn(
                "系统时间早于",
                auth.check_access("试用", t0 + dt.timedelta(days=1), p),
            )
            self.assertEqual(auth.check_access("admin", t0, p), "")
            self.assertEqual(
                auth.check_access("admin", t0 + dt.timedelta(days=4), p), ""
            )
            p.unlink()
            self.assertIsNone(auth.init_admin(path=p))
            self.assertEqual(auth.load(p)["users"], {})

    def test_trial_flow_in_window_and_report(self):
        import datetime as dt
        import http.client
        import threading
        import urllib.parse

        from docx import Document

        from spm_report import auth, web, web_state
        from tests.web_support import preview_data

        with tempfile.TemporaryDirectory() as d:
            auth.USERS_PATH = Path(d) / "users.json"
            auth.set_password("admin", "Pw-123456", role="admin")
            web.Handler.open_after = False
            httpd = web.serve("csv", port=0, open_browser=False)
            web_state.STATE["settings"].output_dir = Path(d)
            port = httpd.server_address[1]
            threading.Thread(target=httpd.serve_forever, daemon=True).start()
            try:

                def req(method, path, form=None, cookie=""):
                    c = http.client.HTTPConnection("127.0.0.1", port)
                    body = (
                        urllib.parse.urlencode(form or {}, doseq=True)
                        if form is not None
                        else None
                    )
                    c.request(
                        method,
                        path,
                        body,
                        {
                            "Content-Type": "application/x-www-form-urlencoded",
                            "Cookie": cookie,
                        },
                    )
                    r = c.getresponse()
                    return (
                        r.status,
                        (r.getheader("Set-Cookie") or "").split(";")[0],
                        r.read().decode("utf-8"),
                    )

                _, ck, _ = req(
                    "POST", "/login", {"user": "admin", "password": "Pw-123456"}
                )
                _, _, h = req("GET", "/admin?edit=%2B", cookie=ck)
                self.assertIn("试用 3 天", h)
                _, _, h = req(
                    "POST",
                    "/admin/adduser",
                    {
                        "name": "客户试用",
                        "password": "Try-123456",
                        "trial": "3",
                        "confirm_pw": "Pw-123456",
                    },
                    ck,
                )
                self.assertIn("已添加试用账号 客户试用（有效期 3 天", h)
                self.assertIn("试用 3 天，尚未登录", h)
                _, ckt, home = req(
                    "POST",
                    "/login",
                    {"user": "客户试用", "password": "Try-123456"},
                )
                self.assertIn("name=machine", home)
                self.assertNotIn("高级选项", home)
                pv = preview_data(
                    {"db": ["BONM"], "machine": ["YM-7001"], "item": ["HDm"]},
                    trial=True,
                )["html"]
                self.assertIn("（试用版）", pv)
                _, _, h = req(
                    "POST",
                    "/generate",
                    {"db": "BONM", "machine": ["YM-7001"], "item": ["HDm"]},
                    ckt,
                )
                self.assertIn("已生成", h)
                doc = Document(str(next(Path(d).glob("报告_*.docx"))))
                head = "\n".join(
                    p.text for p in doc.sections[0].header.paragraphs
                )
                self.assertIn("数据来源：SPM Condmaster Ruby　（试用版）", head)
                self.assertEqual(len(doc.sections[0].header.paragraphs), 3)
                data = auth.load()
                data["users"]["客户试用"]["first_login"] = (
                    dt.datetime.now() - dt.timedelta(days=4)
                ).isoformat(timespec="seconds")
                auth.save(data)
                st, _, h = req(
                    "POST",
                    "/generate",
                    {"db": "BONM", "machine": ["YM-7001"], "item": ["HDm"]},
                    ckt,
                )
                self.assertEqual(st, 401)
                st, _, h = req(
                    "POST",
                    "/login",
                    {"user": "客户试用", "password": "Try-123456"},
                )
                self.assertEqual(st, 403)
                self.assertIn("试用期已结束", h)
                _, _, h = req("GET", "/admin", cookie=ck)
                self.assertIn("试用期已结束", h)
                for f in Path(d).glob("报告_*.docx"):
                    f.unlink()
                req(
                    "POST",
                    "/generate",
                    {"db": "BONM", "machine": ["YM-7001"], "item": ["HDm"]},
                    ck,
                )
                doc = Document(str(next(Path(d).glob("报告_*.docx"))))
                self.assertNotIn(
                    "试用版",
                    "\n".join(
                        p.text for p in doc.sections[0].header.paragraphs
                    ),
                )
            finally:
                httpd.shutdown()
                auth.USERS_PATH = auth.ROOT / "users.json"


class DbConnectionTest(unittest.TestCase):
    def test_settings_saved_with_encrypted_password(self):
        from spm_report.config import (
            load_settings,
            save_db_settings,
            server_string,
        )

        self.assertEqual(server_string("远端", "10.1.2.3", ""), "10.1.2.3,1433")
        self.assertEqual(server_string("远端", "主机A", "1500"), "主机A,1500")
        self.assertEqual(
            server_string("本机", ".\\SQLEXPRESS"), ".\\SQLEXPRESS"
        )
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "settings.ini"
            p.write_text(
                "[数据源]\n类型 = mock\n输出文件夹 = out\n", encoding="utf-8"
            )
            save_db_settings(
                {
                    "模式": "远端",
                    "主机": "10.1.2.3",
                    "端口": "1433",
                    "登录方式": "sql",
                    "账号": "reader",
                    "密码": "S3cret!密码",
                    "数据库": "BONM, CNTV",
                },
                p,
            )
            raw = p.read_text(encoding="utf-8")
            self.assertNotIn("S3cret", raw)
            self.assertIn("输出文件夹 = out", raw)
            s = load_settings(p)
            self.assertEqual(
                (s.source, s.server, s.auth, s.user, s.password, s.databases),
                (
                    "sql",
                    "10.1.2.3,1433",
                    "sql",
                    "reader",
                    "S3cret!密码",
                    ["BONM", "CNTV"],
                ),
            )

    def test_window_test_then_save_admin_only(self):
        import http.client
        import threading
        import urllib.parse

        from spm_report import auth, config, web
        from spm_report.sources import sql as sqlmod

        with tempfile.TemporaryDirectory() as d:
            auth.USERS_PATH = Path(d) / "users.json"
            auth.set_password("admin", "Pw-123456", role="admin")
            auth.set_password("op", "Op-123456", role="operator")
            ini = Path(d) / "settings.ini"
            ini.write_text("[数据源]\n类型 = mock\n", encoding="utf-8")
            orig_load, orig_save, orig_test = (
                web.load_settings,
                config.save_db_settings,
                sqlmod.test_connection,
            )
            config_load = config.load_settings
            web.load_settings = config.load_settings = lambda: config_load(ini)
            config.save_db_settings = lambda v: orig_save(v, ini)
            seen = []

            def fake_test(s):
                seen.append((s.server, s.auth, s.user, s.password))
                if s.password != "right":
                    raise RuntimeError("登录失败：账号或密码错误")
                return ["BONM", "CNTV"]

            sqlmod.test_connection = fake_test
            web.Handler.open_after = False
            httpd = web.serve("csv", port=0, open_browser=False)
            port = httpd.server_address[1]
            threading.Thread(target=httpd.serve_forever, daemon=True).start()
            try:

                def req(method, path, form=None, cookie=""):
                    c = http.client.HTTPConnection("127.0.0.1", port)
                    body = (
                        urllib.parse.urlencode(form or {}, doseq=True)
                        if form is not None
                        else None
                    )
                    c.request(
                        method,
                        path,
                        body,
                        {
                            "Content-Type": "application/x-www-form-urlencoded",
                            "Cookie": cookie,
                        },
                    )
                    r = c.getresponse()
                    return (
                        r.status,
                        (r.getheader("Set-Cookie") or "").split(";")[0],
                        r.read().decode("utf-8"),
                    )

                _, ck, home = req(
                    "POST", "/login", {"user": "admin", "password": "Pw-123456"}
                )
                self.assertIn("href=/db", home)
                st, _, h = req("GET", "/db", cookie=ck)
                for word in (
                    "SQL 身份验证",
                    "Windows 身份验证",
                    "服务器名称或 IP",
                    "测试数据库连接",
                    "远端主机",
                    "本机",
                ):
                    self.assertIn(word, h)
                _, ckop, _ = req(
                    "POST", "/login", {"user": "op", "password": "Op-123456"}
                )
                self.assertEqual(req("GET", "/db", cookie=ckop)[0], 403)
                self.assertEqual(
                    req("POST", "/db/test", {"host": "x"}, ckop)[0], 403
                )
                form = {
                    "mode": "远端",
                    "host": "10.1.2.3",
                    "port": "",
                    "auth": "sql",
                    "user": "reader",
                    "password": "wrong",
                }
                st, _, h = req("POST", "/db/save", form, ck)
                self.assertEqual(st, 409)
                _, _, h = req("POST", "/db/test", form, ck)
                self.assertIn("账号或密码错误", h)
                self.assertEqual(
                    seen[-1], ("10.1.2.3,1433", "sql", "reader", "wrong")
                )
                form["password"] = "right"
                _, _, h = req("POST", "/db/test", form, ck)
                self.assertIn("连接成功，2 个库", h)
                st, _, h = req(
                    "POST", "/db/save", dict(form, user="someone-else"), ck
                )
                self.assertEqual(st, 409)
                st, _, h = req("POST", "/db/save", dict(form, password=""), ck)
                self.assertIn("已保存", h)
                s = config_load(ini)
                self.assertEqual(
                    (s.source, s.server, s.password, s.databases),
                    ("sql", "10.1.2.3,1433", "right", ["BONM", "CNTV"]),
                )
                self.assertNotIn("= right", ini.read_text(encoding="utf-8"))
            finally:
                httpd.shutdown()
                (
                    web.load_settings,
                    config.save_db_settings,
                    sqlmod.test_connection,
                ) = orig_load, orig_save, orig_test
                config.load_settings = config_load
                auth.USERS_PATH = auth.ROOT / "users.json"

    def test_missing_driver_is_explained(self):
        from spm_report.config import Settings
        from spm_report.sources.sql import test_connection

        if importlib.util.find_spec("pyodbc") is not None:
            self.skipTest("这台电脑装了 pyodbc")
        with self.assertRaises(RuntimeError) as e:
            test_connection(Settings(source="sql", server="x"))
        self.assertIn("缺少数据库组件", str(e.exception))

    def test_missing_driver_is_explained_where_pyodbc_is_installed(self):
        from spm_report.config import Settings
        from spm_report.sources.sql import test_connection

        with mock.patch.dict(sys.modules, {"pyodbc": None}):
            with self.assertRaises(RuntimeError) as e:
                test_connection(Settings(source="sql", server="x"))
        self.assertIn("缺少数据库组件", str(e.exception))


if __name__ == "__main__":
    unittest.main()
