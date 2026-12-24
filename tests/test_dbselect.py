import http.client
import sys
import tempfile
import threading
import unittest
import urllib.parse
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from spm_report import auth, web, web_form, web_state


class DbSelectTest(unittest.TestCase):
    def setUp(self):
        d = Path(tempfile.mkdtemp())
        auth.USERS_PATH = d / "users.json"
        auth.set_password("admin", "Pw-123456", role="admin")
        web.Handler.open_after = False
        self.httpd = web.serve("mock", port=0, open_browser=False)
        web_state.STATE["settings"].output_dir = d
        self.port = self.httpd.server_address[1]
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()
        self.addCleanup(self.httpd.shutdown)
        self.ck = self.req(
            "POST", "/login", {"user": "admin", "password": "Pw-123456"}
        )[1]

    def req(self, method, path, form=None, cookie=""):
        c = http.client.HTTPConnection("127.0.0.1", self.port)
        body = urllib.parse.urlencode(form or {}, doseq=True)
        c.request(
            method,
            path,
            body if form is not None else None,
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

    def _add(self, name):
        form = {
            "name": name,
            "password": "Pw-123456",
            "confirm_pw": "Pw-123456",
        }
        return self.req("POST", "/admin/adduser", form, self.ck)[2]

    def test_refresh_keeps_chosen_db(self):
        web_state.STATE.pop("last_db", None)
        self.req("POST", "/devices", {"db": "BONM"}, self.ck)
        home = self.req("GET", "/", None, self.ck)[2]
        self.assertIn("<option value='BONM' selected>", home)

    def test_devices_endpoint_returns_devices_of_chosen_db(self):
        st, _, cntv = self.req("POST", "/devices", {"db": "CNTV"}, self.ck)
        self.assertEqual(st, 200)
        self.assertIn("A-0002", cntv)
        st, _, bonm = self.req("POST", "/devices", {"db": "BONM"}, self.ck)
        self.assertEqual(st, 200)
        self.assertNotIn("A-0002", bonm)
        self.assertIn("YM-7001", bonm)

    def test_database_change_does_not_reuse_previous_database_selections(self):
        import json

        form = {
            "db": "BONM",
            "selection_db": "CNTV",
            "machine": ["A-0002"],
            "item": ["HDm"],
        }
        st, _, body = self.req("POST", "/devices", form, self.ck)
        self.assertEqual(st, 200)
        result = json.loads(body)
        self.assertIn("name=machine value='YM-7001' checked", result["devices"])
        self.assertIn("value='速度 RMS' checked", result["items"])

    def test_same_database_refresh_preserves_selections(self):
        import json

        form = {
            "db": "BONM",
            "selection_db": "BONM",
            "machine": ["YM-7001"],
            "item": ["HDm"],
        }
        _, _, body = self.req("POST", "/devices", form, self.ck)
        result = json.loads(body)
        self.assertIn("value='HDm' checked", result["items"])
        self.assertNotIn("value='速度 RMS' checked", result["items"])

    def test_main_page_has_confirm_button_and_devbox(self):
        _, _, home = self.req("GET", "/", cookie=self.ck)
        self.assertIn("id=devbox", home)
        self.assertIn("选定", home)


if __name__ == "__main__":
    unittest.main()


class PortFallbackTest(unittest.TestCase):
    def setUp(self):
        d = Path(tempfile.mkdtemp())
        auth.USERS_PATH = d / "users.json"
        auth.set_password("admin", "Pw-123456", role="admin")
        web.Handler.open_after = False

    def test_busy_port_falls_back(self):
        import socket

        busy = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        busy.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        busy.bind(("127.0.0.1", 0))
        busy.listen()
        taken = busy.getsockname()[1]
        self.addCleanup(busy.close)
        httpd = web.serve("mock", port=taken, open_browser=False)
        self.addCleanup(
            httpd.server_close
        )  # 没跑 serve_forever，用 server_close 释放端口（shutdown 会死等）
        self.assertNotEqual(httpd.server_address[1], taken)
        self.assertGreater(httpd.server_address[1], 0)


class SelectionDbGuardTest(unittest.TestCase):
    def setUp(self):
        from spm_report.config import Settings
        from spm_report.sources.mock import MockSource

        web_state.STATE["source"] = MockSource()
        web_state.STATE["settings"] = Settings()

    def _chosen(self):
        src = web_state.STATE["source"]
        dbs = src.list_databases()
        return [m.no for m in src.list_machines(dbs[0])]

    def _problem(self, db, machines):
        sel, prob = web_form.selection(
            {
                "db": [db],
                "machine": machines,
                "item": ["HDm"],
                "period": ["latest"],
            }
        )
        self.assertIsNone(sel)
        return prob

    def test_empty_db_rejected(self):
        self.assertIn("数据库", self._problem("", self._chosen()))

    def test_unknown_db_rejected(self):
        self.assertIn("不存在的库", self._problem("不存在的库", self._chosen()))

    def test_stale_machines_rejected(self):
        self.assertIn("请刷新页面", self._problem("BONM", self._chosen()))

    def test_partly_stale_machines_rejected(self):
        self.assertIn(
            "别库设备", self._problem("CNTV", self._chosen()[:1] + ["别库设备"])
        )

    def test_valid_db_is_respected(self):
        src = web_state.STATE["source"]
        cntv = src.list_databases()[0]
        chosen = [m.no for m in src.list_machines(cntv)]
        f = {
            "db": [cntv],
            "machine": chosen,
            "item": ["HDm"],
            "period": ["latest"],
        }
        sel, prob = web_form.selection(f)
        self.assertIsNotNone(sel, prob)
        self.assertEqual(len(sel.devices), len(chosen))


class GenerateGuardHttpTest(DbSelectTest):
    def _docx(self):
        return list(web_state.STATE["settings"].output_dir.glob("*.docx"))

    def _machines(self):
        src = web_state.STATE["source"]
        return [m.no for m in src.list_machines("CNTV")]

    def test_generate_writes_no_file_when_stale(self):
        form = {
            "db": "BONM",
            "machine": self._machines(),
            "item": "HDm",
            "period": "latest",
        }
        st, _, body = self.req("POST", "/generate", form, self.ck)
        self.assertEqual(st, 200)
        self.assertNotIn("已生成", body)
        self.assertEqual(self._docx(), [])

    def test_operator_generate_still_works(self):
        self.req(
            "POST", "/devices", {"db": "CNTV"}, self.ck
        )  # the admin has chosen the report database
        auth.set_password("op", "Pw-123456", role="operator")
        ck = self.req(
            "POST", "/login", {"user": "op", "password": "Pw-123456"}
        )[1]
        form = {
            "db": "CNTV",
            "machine": self._machines(),
            "item": "HDm",
            "period": "latest",
        }
        _, _, body = self.req("POST", "/generate", form, ck)
        self.assertIn("已生成 2 台", body)
        self.assertEqual(len(self._docx()), 1)

    def test_page_keeps_chosen_db_after_rerender(self):
        form = {
            "db": "BONM",
            "machine": self._machines(),
            "item": "HDm",
            "period": "latest",
        }
        _, _, body = self.req("POST", "/generate", form, self.ck)
        self.assertIn("<option value='BONM' selected>", body)
        self.assertNotIn("<option value='CNTV' selected>", body)

    def test_operator_uses_current_db_not_stale_page(self):
        self.req(
            "POST", "/devices", {"db": "CNTV"}, self.ck
        )  # the admin has chosen the report database
        auth.set_password("op", "Pw-123456", role="operator")
        ck = self.req(
            "POST", "/login", {"user": "op", "password": "Pw-123456"}
        )[1]
        form = {
            "db": "旧连接的库",
            "machine": self._machines(),
            "item": "HDm",
            "period": "latest",
        }
        _, _, body = self.req("POST", "/generate", form, ck)
        self.assertIn("已生成 2 台", body)

    def test_option_value_keeps_exact_db_name(self):
        src = web_state.STATE["source"]
        real = src.list_databases
        src.list_databases = lambda: ["SPM  2"]
        self.addCleanup(setattr, src, "list_databases", real)
        _, _, body = self.req("GET", "/", cookie=self.ck)
        self.assertIn("<option value='SPM  2'", body)


class DemoDataTest(unittest.TestCase):
    def test_every_demo_point_shows_all_default_values(self):
        from spm_report.render_report import DEFAULT_ITEMS, table_rows
        from spm_report.sources.mock import MockSource

        src = MockSource()
        for db in src.list_databases():
            for m in src.list_machines(db):
                rows = table_rows(src.readings(db, m), DEFAULT_ITEMS)
                self.assertTrue(rows, m.no)
                self.assertFalse([r for r in rows if "..." in r], m.no)


class DemoLabelAndDateTest(DbSelectTest):
    def _gen(self, **kw):
        form = {
            "db": "CNTV",
            "machine": ["A-0002"],
            "item": "HDm",
            "period": "range",
            **kw,
        }
        return self.req("POST", "/generate", form, self.ck)[2]

    def test_demo_page_has_banner(self):
        self.assertIn("id=demobar", self.req("GET", "/", cookie=self.ck)[2])

    def test_real_source_has_no_banner(self):
        web_state.STATE["source"].is_mock = False
        self.addCleanup(delattr, web_state.STATE["source"], "is_mock")
        self.assertNotIn("id=demobar", self.req("GET", "/", cookie=self.ck)[2])

    def test_demo_report_is_marked(self):
        from docx import Document

        self._gen(period="latest")
        f = list(web_state.STATE["settings"].output_dir.glob("*.docx"))[0]
        self.assertIn(
            "【演示数据】",
            "\n".join(p.text for p in Document(str(f)).paragraphs),
        )

    def test_garbage_date_rejected(self):
        for kw in ({"date_from": "abc"}, {"date_to": "2026-13-45"}):
            self.assertNotIn("已生成", self._gen(**kw))
            self.assertIn("日期", self._gen(**kw))
        self.assertFalse(
            list(web_state.STATE["settings"].output_dir.glob("*.docx"))
        )

    def test_demo_banner_links_to_connection_page(self):
        self.assertIn("<a href=/db", self.req("GET", "/", cookie=self.ck)[2])


class ImportThenOpenTest(unittest.TestCase):
    def test_main_continues_after_import(self):
        from unittest import mock

        from spm_report import license as lic

        httpd = mock.Mock()
        httpd.serve_forever.side_effect = KeyboardInterrupt
        # running_url reads the port file in the app folder, which a server started by
        # another test in a parallel CI worker can hold; this test is about the import.
        with (
            mock.patch.object(web, "running_url", return_value=None),
            mock.patch.object(
                web, "serve", side_effect=[web.NoLicense("没证书"), httpd]
            ) as s,
            mock.patch.object(lic, "notify", return_value=True),
        ):
            web.main([])
        self.assertEqual(s.call_count, 2)

    def test_main_stops_if_not_imported(self):
        from unittest import mock

        from spm_report import license as lic

        with (
            mock.patch.object(web, "running_url", return_value=None),
            mock.patch.object(
                web, "serve", side_effect=web.NoLicense("没证书")
            ),
            mock.patch.object(lic, "notify", return_value=False),
        ):
            with self.assertRaises(web.NoLicense):
                web.main([])


class AccountNameTest(DbSelectTest):
    def test_long_or_multiline_name_rejected(self):
        for name in ("长" * 200, "a\nb"):
            self.assertIn("账号名", self._add(name))
            self.assertNotIn(
                name, auth.load_users() if hasattr(auth, "load_users") else {}
            )

    def test_normal_name_ok(self):
        self.assertIn("已添加操作员 小王", self._add("小王"))


class PostRefresh(DbSelectTest):
    """A page answered to a POST puts the GET address back in the address bar,
    so F5 reloads the page instead of sending the form again."""

    @staticmethod
    def address_bar_reset_to(home):
        return f"history.replaceState(null,'','{home}')"

    def test_failed_login_page_points_back_to_home(self):
        st, _, page = self.req(
            "POST", "/login", {"user": "admin", "password": "wrong"}
        )
        self.assertEqual(st, 401)
        self.assertIn(self.address_bar_reset_to("/"), page)

    def test_admin_page_after_adding_an_operator_points_back_to_admin(self):
        page = self._add("小李")
        self.assertIn("已添加操作员 小李", page)
        self.assertIn(self.address_bar_reset_to("/admin"), page)

    def test_database_page_after_a_failed_test_points_back_to_db(self):
        page = self.req("POST", "/db/test", {"host": ""}, self.ck)[2]
        self.assertIn("请输入服务器名称或 IP 地址", page)
        self.assertIn(self.address_bar_reset_to("/db"), page)

    def test_pictures_page_after_a_failed_upload_points_back_to_pictures(self):
        form = {"machine": "NO-SUCH"}
        page = self.req("POST", "/pictures/upload", form, self.ck)[2]
        self.assertIn("未找到该设备", page)
        self.assertIn(self.address_bar_reset_to("/pictures"), page)


class InstallerChinese(unittest.TestCase):
    def test_installer_uses_bundled_chinese(self):
        from pathlib import Path

        d = Path(__file__).resolve().parents[1] / "ci" / "installer"
        self.assertIn(
            'MessagesFile: "ChineseSimplified.isl"',
            (d / "SPMReport.iss").read_text(encoding="utf-8-sig"),
        )
        self.assertIn(
            "LanguageName=简体中文",
            (d / "ChineseSimplified.isl").read_text(encoding="utf-8-sig"),
        )


class ResultVisible(unittest.TestCase):
    def test_result_scrolls_into_view(self):
        pkg = Path(__file__).resolve().parents[1] / "spm_report"
        src = "".join(  # web.py is split into web_*.py pieces
            p.read_text("utf-8") for p in sorted(pkg.glob("web*.py"))
        )
        self.assertIn("getElementById('done').scrollIntoView", src)


class OpenFileNoBlock(unittest.TestCase):
    def test_windows_open_does_not_wait_for_app_picker(self):
        import os
        import sys
        import time
        from unittest import mock

        from spm_report import web_report

        gate = threading.Event()
        with (
            mock.patch.object(sys, "platform", "win32"),
            mock.patch.object(
                os,
                "startfile",
                side_effect=lambda p, verb: gate.wait(5),
                create=True,
            ),
        ):
            t0 = time.time()
            web_report.open_file("x.docx")
            self.assertLess(time.time() - t0, 1)
        gate.set()


class AppIcon(unittest.TestCase):
    def test_exes_and_installer_use_our_icon(self):
        root = Path(__file__).resolve().parents[1]
        self.assertTrue((root / "ci" / "app" / "spm.ico").stat().st_size > 1000)
        ps = (root / "tools" / "windows" / "build_wuying.ps1").read_text(
            encoding="utf-8-sig"
        )
        self.assertEqual(ps.count("--icon spm.ico"), 2)
        self.assertIn(
            "SetupIconFile=..\\app\\spm.ico",
            (root / "ci" / "installer" / "SPMReport.iss").read_text(
                encoding="utf-8-sig"
            ),
        )


class StaleAutofillHint(unittest.TestCase):
    def test_wrong_login_mentions_browser_autofill(self):
        pkg = Path(__file__).resolve().parents[1] / "spm_report"
        src = "".join(  # web.py is split into web_*.py pieces
            p.read_text("utf-8") for p in sorted(pkg.glob("web*.py"))
        )
        self.assertIn("如浏览器自动填入了旧密码", src)
