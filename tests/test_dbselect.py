"""Choosing a Database, on the Client's real Databases (tests/real_export.py: BONM, the recorded
export, and SITEDB, the same rows with D-00001 called D-00002 and one Reading changed).

The demo tests at the end read the app's own demo data (`serve("mock")`): that is the feature
they are about."""

import http.client
import json
import sys
import tempfile
import threading
import unittest
import urllib.parse
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from spm_report import auth, web, web_form, web_state
from spm_report.config import Settings
from tests.live_app import LiveApp
from tests.real_export import (
    CHANGED,
    DATABASE,
    MACHINE,
    RENAMED,
    SECOND,
    Databases,
)


class TwoDatabases(LiveApp):
    def make_source(self, folder):
        return Databases(folder)

    def machines(self, db):
        return [m.no for m in self.src.list_machines(db)]


class DbSelectTest(TwoDatabases):
    def test_refresh_keeps_chosen_db(self):
        web_state.STATE.pop("last_db", None)
        self.req("POST", "/devices", {"db": SECOND}, "admin")
        home = self.req("GET", "/", who="admin").text
        self.assertIn(f"<option value='{SECOND}' selected>", home)

    def test_devices_endpoint_returns_devices_of_chosen_db(self):
        second = self.req("POST", "/devices", {"db": SECOND}, "admin")
        self.assertEqual(second.status, 200)
        self.assertIn(RENAMED, second.text)
        self.assertNotIn("D-00001", second.text)
        first = self.req("POST", "/devices", {"db": DATABASE}, "admin")
        self.assertEqual(first.status, 200)
        self.assertNotIn(RENAMED, first.text)
        self.assertIn("D-00001", first.text)

    def test_database_change_does_not_reuse_previous_database_selections(self):
        form = {
            "db": DATABASE,
            "selection_db": SECOND,
            "machine": [RENAMED],
            "item": ["HDm"],
        }
        got = self.req("POST", "/devices", form, "admin")
        self.assertEqual(got.status, 200)
        result = json.loads(got.text)
        self.assertIn("name=machine value='YM-7001' checked", result["devices"])
        self.assertIn("value='速度 RMS' checked", result["items"])

    def test_same_database_refresh_preserves_selections(self):
        form = {
            "db": DATABASE,
            "selection_db": DATABASE,
            "machine": ["YM-7001"],
            "item": ["HDm"],
        }
        result = json.loads(self.req("POST", "/devices", form, "admin").text)
        self.assertIn("value='HDm' checked", result["items"])
        self.assertNotIn("value='速度 RMS' checked", result["items"])
        self.assertNotIn("value='YM-7001A' checked", result["devices"])

    def test_main_page_has_confirm_button_and_devbox(self):
        home = self.req("GET", "/", who="admin").text
        self.assertIn("id=devbox", home)
        self.assertIn("选定", home)

    def test_real_databases_show_no_demo_banner(self):
        self.assertNotIn("id=demobar", self.req("GET", "/", who="admin").text)


class ChosenDatabaseTest(TwoDatabases):
    def test_a_database_the_server_does_not_list_has_no_devices(self):
        got = json.loads(
            self.req("POST", "/devices", {"db": "NOPE"}, "admin").text
        )
        self.assertEqual(
            got["devices"], "<div class=cap>当前数据库中没有设备</div>"
        )

    def test_the_header_names_the_database_on_the_page(self):
        self.assertIn(
            f"id=dbname>{DATABASE}", self.req("GET", "/", who="admin").text
        )
        self.req("POST", "/devices", {"db": SECOND}, "admin")
        self.assertIn(
            f"id=dbname>{SECOND}", self.req("GET", "/", who="admin").text
        )

    def test_a_machine_without_readings_is_listed_but_cannot_be_ticked(self):
        got = json.loads(
            self.req("POST", "/devices", {"db": SECOND}, "admin").text
        )
        self.assertIn(
            f"name=machine value='{RENAMED}' disabled", got["devices"]
        )
        self.assertIn("name=machine value='YM-7001A' checked", got["devices"])

    def test_the_estimate_counts_the_machines_of_the_chosen_database(self):
        form = {
            "db": [SECOND],
            "machine": ["YM-7001A", RENAMED],
            "item": ["速度 RMS"],
            "period": ["latest"],
        }
        self.assertEqual(
            web_form.estimate_text(form)["text"],
            f"预计 2 页（YM-7001A 1 页，{RENAMED} 1 页）",
        )

    def test_a_machine_of_the_chosen_database_makes_a_report(self):
        form = {
            "db": SECOND,
            "machine": [RENAMED],
            "item": "速度 RMS",
            "period": "latest",
        }
        got = self.req("POST", "/generate", form, "admin").text
        self.assertIn("已生成 1 台设备的报告", got)

    def test_a_machine_of_the_other_database_is_named_and_nothing_is_written(
        self,
    ):
        form = {
            "db": DATABASE,
            "machine": [RENAMED],
            "item": "速度 RMS",
            "period": "latest",
        }
        got = self.req("POST", "/generate", form, "admin").text
        self.assertIn(f"设备 {RENAMED} 不在「{DATABASE}」里，请刷新页面", got)
        out = web_state.STATE["settings"].output_dir
        self.assertEqual(list(out.glob("*.docx")), [])

    def test_the_preview_reads_the_value_of_the_chosen_database(self):
        def preview(db):
            form = {
                "db": db,
                "machine": [MACHINE],
                "item": "速度 RMS",
                "period": "latest",
            }
            return self.req("POST", "/preview", form, "admin").text

        self.assertIn(f"{CHANGED:.2f}", preview(SECOND))
        self.assertNotIn(f"{CHANGED:.2f}", preview(DATABASE))

    def test_a_server_with_one_database_offers_only_that_one(self):
        self.src.names = [SECOND]
        home = self.req("GET", "/", who="admin").text
        self.assertIn(f"<option value='{SECOND}'", home)
        self.assertNotIn(f"<option value='{DATABASE}'", home)


class SelectionDbGuardTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        old = dict(web_state.STATE)
        self.addCleanup(
            lambda: (web_state.STATE.clear(), web_state.STATE.update(old))
        )
        self.src = web_state.STATE["source"] = Databases(Path(tmp.name))
        web_state.STATE["settings"] = Settings()

    def _machines_of(self, db):
        return [m.no for m in self.src.list_machines(db)]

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
        self.assertIn("数据库", self._problem("", self._machines_of(DATABASE)))

    def test_unknown_db_rejected(self):
        self.assertIn(
            "不存在的库",
            self._problem("不存在的库", self._machines_of(DATABASE)),
        )

    def test_machines_of_the_other_database_are_rejected(self):
        problem = self._problem(DATABASE, self._machines_of(SECOND))
        self.assertIn(RENAMED, problem)
        self.assertIn("请刷新页面", problem)

    def test_partly_stale_machines_rejected(self):
        self.assertIn(
            RENAMED,
            self._problem(
                DATABASE, self._machines_of(DATABASE)[:1] + [RENAMED]
            ),
        )

    def test_valid_db_is_respected(self):
        chosen = self._machines_of(SECOND)
        f = {
            "db": [SECOND],
            "machine": chosen,
            "item": ["HDm"],
            "period": ["latest"],
        }
        sel, prob = web_form.selection(f)
        self.assertIsNotNone(sel, prob)
        self.assertEqual(len(sel.devices), len(chosen))
        self.assertEqual({m.db for m, _ in sel.devices}, {SECOND})


class GenerateGuardHttpTest(TwoDatabases):
    def _docx(self):
        return list(web_state.STATE["settings"].output_dir.glob("*.docx"))

    def _form(self, db):
        return {
            "db": db,
            "machine": self.machines(SECOND),
            "item": "HDm",
            "period": "latest",
        }

    def test_generate_writes_no_file_when_stale(self):
        got = self.req("POST", "/generate", self._form(DATABASE), "admin")
        self.assertEqual(got.status, 200)
        self.assertNotIn("已生成", got.text)
        self.assertEqual(self._docx(), [])

    def test_operator_generate_still_works(self):
        self.req("POST", "/devices", {"db": SECOND}, "admin")
        got = self.req("POST", "/generate", self._form(SECOND), "op").text
        self.assertIn(f"已生成 {len(self.machines(SECOND))} 台", got)
        self.assertEqual(len(self._docx()), 1)

    def test_page_keeps_chosen_db_after_rerender(self):
        got = self.req("POST", "/generate", self._form(DATABASE), "admin").text
        self.assertIn(f"<option value='{DATABASE}' selected>", got)
        self.assertNotIn(f"<option value='{SECOND}' selected>", got)

    def test_operator_uses_current_db_not_stale_page(self):
        self.req("POST", "/devices", {"db": SECOND}, "admin")
        got = self.req("POST", "/generate", self._form("旧连接的库"), "op").text
        self.assertIn(f"已生成 {len(self.machines(SECOND))} 台", got)

    def test_option_value_keeps_exact_db_name(self):
        # No recorded Database name has two spaces in a row; this one name is made up,
        # because the page must keep a name exactly as the server lists it.
        self.src.names = [DATABASE, "SPM  2"]
        got = self.req("GET", "/", who="admin").text
        self.assertIn("<option value='SPM  2'", got)

    def test_garbage_date_rejected(self):
        for kw in ({"date_from": "abc"}, {"date_to": "2026-13-45"}):
            form = dict(self._form(SECOND), period="range", **kw)
            got = self.req("POST", "/generate", form, "admin").text
            self.assertNotIn("已生成", got)
            self.assertIn("日期", got)
        self.assertEqual(self._docx(), [])


class AccountNameTest(LiveApp):
    def _add(self, name):
        form = {
            "name": name,
            "password": "Pw-123456",
            "confirm_pw": "Pw-123456",
        }
        return self.req("POST", "/admin/adduser", form, "admin").text

    def test_long_or_multiline_name_rejected(self):
        for name in ("长" * 200, "a\nb"):
            self.assertIn("账号名", self._add(name))
            self.assertNotIn(
                name, auth.load_users() if hasattr(auth, "load_users") else {}
            )

    def test_normal_name_ok(self):
        self.assertIn("已添加操作员 小王", self._add("小王"))


class DemoServer(unittest.TestCase):
    """The app on its own demo data, as `serve("mock")` starts it."""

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


class DemoLabelTest(DemoServer):
    def test_demo_page_has_banner(self):
        self.assertIn("id=demobar", self.req("GET", "/", cookie=self.ck)[2])

    def test_demo_report_is_marked(self):
        from docx import Document

        form = {
            "db": "CNTV",
            "machine": ["A-0002"],
            "item": "HDm",
            "period": "latest",
        }
        self.req("POST", "/generate", form, self.ck)
        f = list(web_state.STATE["settings"].output_dir.glob("*.docx"))[0]
        self.assertIn(
            "【演示数据】",
            "\n".join(p.text for p in Document(str(f)).paragraphs),
        )

    def test_demo_banner_links_to_connection_page(self):
        self.assertIn("<a href=/db", self.req("GET", "/", cookie=self.ck)[2])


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


class PostRefresh(unittest.TestCase):
    def test_post_pages_reset_address(self):
        from spm_report.web_handler import _back_to_get

        b = b"<html><body>x</body></html>"
        for path, home in (
            ("/login", "/"),
            ("/generate", "/"),
            ("/setup", "/"),
            ("/admin/save", "/admin"),
            ("/db/test", "/db"),
            ("/pictures/upload", "/pictures"),
        ):
            self.assertIn(
                f"history.replaceState(null,'','{home}')".encode(),
                _back_to_get(path, b),
                path,
            )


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
