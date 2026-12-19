"""Ticket 30: every operator route works in the database an admin chose, never the first one by name."""

import http.client
import json
import tempfile
import threading
import unittest
import urllib.parse
from datetime import datetime
from pathlib import Path
from unittest import mock

from spm_report import auth, config, ui_settings, web, web_state
from spm_report.model import Machine, Reading
from spm_report.sources.mock import MockSource

T = datetime(2026, 9, 22, 8, 42, 8)
VALUE = {
    "ALPHA": 11,
    "BRAVO": 77,
}  # the same machine number M-100 reads differently in each database


class TwoDbSource(MockSource):
    is_mock = False

    def __init__(self, names=("ALPHA", "BRAVO")):
        self.names = list(names)

    def list_databases(self):
        return list(self.names)

    def list_machines(self, database):
        if database not in self.names:
            return []
        return [
            Machine(database[0] + "1", "M-100", "shared number"),
            Machine(database[0] + "2", database[0] + "-ONLY", "only here"),
        ]

    def readings(self, database, machine):
        return [
            Reading(
                machine.no + "-01", "point", "HDm", VALUE[database], "HDn", T
            )
        ]


class OperatorDbTest(unittest.TestCase):
    def setUp(self):
        d = Path(tempfile.mkdtemp())
        auth.USERS_PATH = d / "users.json"
        auth.set_password("admin", "pw-123456", role="admin")
        auth.set_password("op", "pw-123456", role="operator")
        for obj, name, value in (
            (ui_settings, "PATH", d / "ui_settings.json"),
            (ui_settings, "REPORT_DB_PATH", d / "report_db.json"),
        ):
            p = mock.patch.object(obj, name, value, create=True)
            p.start()
            self.addCleanup(p.stop)
        for name in ("open_after", "print_after"):
            p = mock.patch.object(web.Handler, name, False)
            p.start()
            self.addCleanup(p.stop)
        self.out = d
        self.start()
        self.admin = self.login("admin")
        self.op = self.login("op")

    def start(self, restart=False):
        serve = web.serve.real if restart else web.serve
        self.httpd = serve("mock", port=0, open_browser=False)
        web_state.STATE["settings"].output_dir = self.out
        web_state.STATE["source"] = self.src = TwoDbSource()
        self.port = self.httpd.server_address[1]
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()
        self.addCleanup(self.httpd.shutdown)

    def login(self, who):
        return self.req(
            "POST", "/login", {"user": who, "password": "pw-123456"}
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
            r.read().decode("utf-8", "replace"),
        )

    def admin_picks(self, db):
        self.req("POST", "/devices", {"db": db}, self.admin)

    def form(self, db="ALPHA", **kw):
        """What an operator's browser sends. The db is deliberately the wrong one."""
        return {
            "db": db,
            "machine": "M-100",
            "item": "HDm",
            "period": "latest",
            **kw,
        }

    def spy_reports(self):
        seen = []

        def spy(devices, cfg, out_path, *a, **k):
            seen.append(
                {m.no: (m.db, [r.value for r in rs]) for m, rs in devices}
            )

        for target in (
            "spm_report.render_pdf.build_pdf",
            "spm_report.render_report.build_report",
        ):
            p = mock.patch(target, spy)
            p.start()
            self.addCleanup(p.stop)
        return seen

    # --- every route reads the database the admin chose ---

    def test_page_and_device_list_show_the_chosen_database(self):
        self.admin_picks("BRAVO")
        page = self.req("GET", "/", cookie=self.op)[2]
        self.assertIn("name=db value='BRAVO'", page)
        self.assertIn("B-ONLY", page)
        self.assertNotIn("A-ONLY", page)
        devices = json.loads(
            self.req("POST", "/devices", {"db": "ALPHA"}, self.op)[2]
        )["devices"]
        self.assertIn("B-ONLY", devices)
        self.assertNotIn("A-ONLY", devices)

    def test_estimate_and_preview_use_the_chosen_database(self):
        self.admin_picks("BRAVO")
        est = json.loads(self.req("POST", "/estimate", self.form(), self.op)[2])
        self.assertNotIn("不在", est["text"])
        self.assertTrue(est["total"])
        prev = json.loads(self.req("POST", "/preview", self.form(), self.op)[2])
        self.assertIn(">77.00<", prev["html"])
        self.assertNotIn(">11.00<", prev["html"])
        self.assertNotIn("不在", prev["text"])

    def test_word_report_uses_the_chosen_database(self):
        self.admin_picks("BRAVO")
        seen = self.spy_reports()
        body = self.req("POST", "/generate", self.form(), self.op)[2]
        self.assertIn("已生成 1 台", body)
        self.assertEqual(seen, [{"M-100": ("BRAVO", [77])}])

    def test_pdf_report_and_print_use_the_chosen_database(self):
        self.admin_picks("BRAVO")
        seen = self.spy_reports()
        self.req("POST", "/generate", self.form(fmt="pdf"), self.op)
        printed = json.loads(
            self.req("POST", "/print", self.form(), self.op)[2]
        )
        self.assertNotIn("没打印：设备", printed["text"])
        self.assertEqual(seen, [{"M-100": ("BRAVO", [77])}] * 2)

    def test_saved_quick_report_uses_the_chosen_database(self):
        self.admin_picks("BRAVO")
        seen = self.spy_reports()
        card = {
            "name": "card",
            "db": "ALPHA",
            "m": ["M-100"],
            "items": ["HDm"],
            "period": "latest",
        }
        self.req("POST", "/quick/save", {"cards": json.dumps([card])}, self.op)
        got = json.loads(
            self.req("POST", "/quick/print", {"i": "0"}, self.op)[2]
        )
        self.assertTrue(got["ok"], got)
        self.assertEqual(seen, [{"M-100": ("BRAVO", [77])}])

    def test_an_old_remembered_form_does_not_pull_the_page_back(self):
        self.admin_picks("ALPHA")
        self.req(
            "POST", "/preview", self.form(), self.op
        )  # the operator's last form now says ALPHA
        self.admin_picks("BRAVO")
        page = self.req("GET", "/", cookie=self.op)[2]
        self.assertIn("name=db value='BRAVO'", page)
        self.assertNotIn("A-ONLY", page)

    def test_operator_picture_request_cannot_name_another_database(self):
        from spm_report.config import ReportConfig
        from spm_report.render_word import save_picture
        from tests.test_per_database import PIXEL

        folder = Path(tempfile.mkdtemp())
        p = mock.patch.object(
            config,
            "load_report",
            lambda *a: ReportConfig(picture_dir=folder, limits=[]),
        )
        p.start()
        self.addCleanup(p.stop)
        save_picture(folder, "ALPHA", "M-100", ".png", PIXEL)
        self.admin_picks("BRAVO")
        self.assertEqual(
            self.req("GET", "/picture?m=M-100&db=ALPHA", cookie=self.op)[0], 404
        )
        self.assertEqual(
            self.req("GET", "/picture?m=M-100&db=ALPHA", cookie=self.admin)[0],
            200,
        )

    # --- the choice belongs to the admin and survives a restart ---

    def test_an_operator_cannot_change_the_choice(self):
        self.admin_picks("BRAVO")
        self.spy_reports()
        self.req("POST", "/devices", {"db": "ALPHA"}, self.op)
        self.req("POST", "/generate", self.form(), self.op)
        self.req("POST", "/print", self.form(), self.op)
        self.req("POST", "/preview", self.form(), self.op)
        self.assertIn(
            "name=db value='BRAVO'", self.req("GET", "/", cookie=self.op)[2]
        )

    def test_the_choice_survives_a_restart(self):
        self.admin_picks("BRAVO")
        self.httpd.shutdown()
        self.start(restart=True)
        op = self.login("op")
        page = self.req("GET", "/", cookie=op)[2]
        self.assertIn("name=db value='BRAVO'", page)
        self.assertIn("B-ONLY", page)

    def test_the_admins_generate_and_preview_also_set_the_choice(self):
        self.spy_reports()
        self.req("POST", "/generate", self.form("BRAVO"), self.admin)
        self.assertIn(
            "name=db value='BRAVO'", self.req("GET", "/", cookie=self.op)[2]
        )
        self.req("POST", "/preview", self.form("ALPHA"), self.admin)
        self.assertIn(
            "name=db value='ALPHA'", self.req("GET", "/", cookie=self.op)[2]
        )

    def test_the_admin_can_not_choose_a_database_that_does_not_exist(self):
        self.admin_picks("BRAVO")
        self.admin_picks("NOPE")
        self.assertIn(
            "name=db value='BRAVO'", self.req("GET", "/", cookie=self.op)[2]
        )

    # --- missing or never chosen: say so, never show another database ---

    def test_chosen_database_gone_gives_a_message_and_no_other_database(self):
        self.admin_picks("BRAVO")
        self.src.names = ["ALPHA"]
        page = self.req("GET", "/", cookie=self.op)[2]
        self.assertIn("BRAVO", page)
        self.assertIn("请联系管理员", page)
        self.assertNotIn("A-ONLY", page)
        seen = self.spy_reports()
        prev = json.loads(self.req("POST", "/preview", self.form(), self.op)[2])
        self.assertIn("请联系管理员", prev["text"])
        self.req("POST", "/generate", self.form(), self.op)
        self.assertEqual(seen, [])

    def test_nothing_chosen_with_several_databases_gives_a_message(self):
        page = self.req("GET", "/", cookie=self.op)[2]
        self.assertIn("管理员还没有选定数据库", page)
        self.assertNotIn("A-ONLY", page)
        seen = self.spy_reports()
        self.req("POST", "/generate", self.form(), self.op)
        self.req("POST", "/print", self.form(), self.op)
        card = {
            "name": "card",
            "db": "ALPHA",
            "m": ["M-100"],
            "items": ["HDm"],
            "period": "latest",
        }
        self.req("POST", "/quick/save", {"cards": json.dumps([card])}, self.op)
        got = json.loads(
            self.req("POST", "/quick/print", {"i": "0"}, self.op)[2]
        )
        self.assertFalse(got["ok"])
        self.assertIn("管理员还没有选定数据库", got["text"])
        self.assertEqual(seen, [])

    def test_nothing_chosen_with_one_database_uses_it(self):
        self.src.names = ["BRAVO"]
        page = self.req("GET", "/", cookie=self.op)[2]
        self.assertIn("name=db value='BRAVO'", page)
        self.assertIn("B-ONLY", page)

    def test_the_admin_page_is_unchanged(self):
        self.admin_picks("BRAVO")
        page = self.req("GET", "/", cookie=self.admin)[2]
        self.assertIn("<option value='BRAVO' selected>", page)
        self.assertIn("<option value='ALPHA'>", page)


if __name__ == "__main__":
    unittest.main()
