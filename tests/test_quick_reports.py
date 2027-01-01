import datetime
import http.client
import json
import os
import sys
import tempfile
import threading
import unittest
import urllib.parse
from pathlib import Path

from spm_report import (
    auth,
    quick,
    ui_settings,
    web,
    web_form,
    web_post_report,
    web_state,
)
from spm_report.render_report import (
    ReportOptions,
    build_report,
    estimate_report_pages,
)
from tests.made_support import made_by_the_app


class CardRequestTest(unittest.TestCase):
    def test_range_moves_to_today(self):
        card = quick.clean_card(
            {
                "name": "泵房",
                "db": "BONM",
                "m": ["YM-7001"],
                "items": ["HDm"],
                "period": "range",
                "from": "2026-11-01",
                "to": "2026-11-05",
            }
        )
        r = quick.card_request(card, today=datetime.date(2026, 12, 20))
        self.assertEqual(
            (r.period.d_from, r.period.d_to),
            (datetime.date(2026, 12, 16), datetime.date(2026, 12, 20)),
        )
        self.assertEqual(r.machines, ("YM-7001",))

    def test_bad_cards_dropped(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "q.json"
            got = quick.save(
                [
                    {"name": "x", "m": []},
                    "junk",
                    {"name": "\x00好", "m": ["A"], "color": "9x"},
                ],
                p,
            )
            self.assertEqual(
                got,
                [
                    {
                        "name": "好",
                        "db": "",
                        "m": ["A"],
                        "items": [],
                        "period": "latest",
                        "color": 0,
                    }
                ],
            )
            self.assertEqual(quick.load(p), got)


class PrintDispatchTest(unittest.TestCase):
    def setUp(self):
        made_by_the_app(self, "report.docx")

    def test_hung_print_does_not_report_success(self):
        from unittest.mock import patch

        with (
            patch.object(sys, "platform", "win32"),
            patch.object(threading, "Thread") as thread,
        ):
            thread.return_value.is_alive.return_value = True
            ok, why = web_post_report.print_file("report.docx")
        self.assertFalse(ok)
        self.assertIn("未确认", why)
        thread.return_value.join.assert_called_once_with(10)

    def test_print_dispatch_returns_success(self):
        from unittest.mock import patch

        with (
            patch.object(sys, "platform", "win32"),
            patch.object(os, "startfile", create=True) as start,
        ):
            self.assertEqual(
                web_post_report.print_file("report.docx"), (True, "")
            )
        start.assert_called_once_with("report.docx", "print")

    def test_print_dispatch_error_is_reported(self):
        from unittest.mock import patch

        with (
            patch.object(sys, "platform", "win32"),
            patch.object(
                os,
                "startfile",
                create=True,
                side_effect=OSError("no printer"),
            ),
        ):
            ok, why = web_post_report.print_file("report.docx")
        self.assertFalse(ok)
        self.assertIn("默认打印机", why)


class PerDeviceThresholdTest(unittest.TestCase):
    def test_each_device_gets_its_own_limits_in_word(self):
        from docx import Document

        from spm_report.config import load_report, load_settings
        from spm_report.sources import make_source

        src = make_source(load_settings(), "csv")
        db = src.list_databases()[0]
        ms = [
            m for m in src.list_machines(db) if m.no in ("YM-7001", "PG-7006")
        ]
        devices = [(m, src.readings(db, m)) for m in ms]
        th = web_form.Thresholds(
            {"速度 RMS": {"停机": 7.2}},
            {"PG-7006": {"速度 RMS": {"停机": 11.0}}},
        )
        with tempfile.TemporaryDirectory() as d:
            out = build_report(
                devices,
                load_report(),
                Path(d) / "r.docx",
                options=ReportOptions(thresholds=th),
            )
            text = "\n".join(
                p.text
                for t in Document(str(out)).tables
                for r in t.rows
                for c in r.cells
                for p in c.paragraphs
            )
            text += "\n".join(p.text for p in Document(str(out)).paragraphs)
        self.assertIn("停机 7.2", text)
        self.assertIn("停机 11", text)
        self.assertEqual(
            len(
                estimate_report_pages(
                    devices, load_report(), options=ReportOptions(thresholds=th)
                )
            ),
            2,
        )


class QuickRoutesTest(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp())
        self.saved = (
            auth.USERS_PATH,
            ui_settings.PATH,
            quick.PATH,
            quick.LAST_PATH,
            web_post_report.print_file,
        )
        auth.USERS_PATH = self.d / "users.json"
        ui_settings.PATH = self.d / "ui.json"
        quick.PATH, quick.LAST_PATH = self.d / "q.json", self.d / "last.json"
        auth.set_password("admin", "pw-123456", role="admin")
        auth.set_password("op", "op-123456", role="operator")
        self.printed = []
        web_post_report.print_file = lambda p, printer="": (
            self.printed.append(p),
            (True, ""),
        )[1]
        web.Handler.open_after = False
        self.httpd = web.serve("csv", port=0, open_browser=False)
        web_state.STATE["settings"].output_dir = self.d
        web_state.STATE.pop("made", None)
        self.port = self.httpd.server_address[1]
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def tearDown(self):
        self.httpd.shutdown()
        (
            auth.USERS_PATH,
            ui_settings.PATH,
            quick.PATH,
            quick.LAST_PATH,
            web_post_report.print_file,
        ) = self.saved
        web.Handler.open_after = True

    def req(self, method, path, form=None, cookie=""):
        c = http.client.HTTPConnection("127.0.0.1", self.port)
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
            r.getheader("Set-Cookie") or "",
            r.read().decode("utf-8"),
        )

    def login(self, who="admin", pw="pw-123456"):
        _, ck, home = self.req("POST", "/login", {"user": who, "password": pw})
        return ck.split(";")[0], ck, home

    def test_save_print_and_open(self):
        ck, _, home = self.login()
        self.assertIn("常用报告", home)
        self.assertIn("Sortable", home)
        cards = [
            {
                "name": "全部设备",
                "db": "BONM",
                "m": ["YM-7001", "PG-7006"],
                "items": ["HDm", "速度 RMS"],
                "period": "latest",
                "color": 0,
            },
            {
                "name": "旧设备",
                "db": "BONM",
                "m": ["没了-01"],
                "items": ["HDm"],
                "period": "latest",
                "color": 1,
            },
        ]
        r = json.loads(
            self.req("POST", "/quick/save", {"cards": json.dumps(cards)}, ck)[2]
        )
        self.assertTrue(r["ok"])
        self.assertIn("全部设备", self.req("GET", "/", cookie=ck)[2])
        r = json.loads(self.req("POST", "/quick/print", {"i": "0"}, ck)[2])
        self.assertTrue(r["ok"], r)
        self.assertRegex(r["text"], r"^已打印 \d+ 页 · 全部设备$")
        self.assertEqual([Path(p).name for p in self.printed], [r["file"]])
        self.assertTrue((self.d / r["file"]).exists())
        self.assertTrue(
            json.loads(self.req("POST", "/open", {"f": r["file"]}, ck)[2])["ok"]
        )
        self.assertFalse(
            json.loads(
                self.req("POST", "/open", {"f": "../users.json"}, ck)[2]
            )["ok"]
        )
        r = json.loads(self.req("POST", "/quick/print", {"i": "1"}, ck)[2])
        self.assertFalse(r["ok"])
        self.assertIn("均不存在", r["text"])
        self.assertFalse(
            json.loads(self.req("POST", "/quick/print", {"i": "9"}, ck)[2])[
                "ok"
            ]
        )

    def test_print_failure_still_gives_word(self):
        web_post_report.print_file = lambda p, printer="": (
            False,
            "没设默认打印机",
        )
        ck, _, _ = self.login("op", "op-123456")
        quick.save(
            [
                {
                    "name": "一台",
                    "db": "BONM",
                    "m": ["YM-7001"],
                    "items": ["HDm"],
                    "period": "latest",
                }
            ]
        )
        r = json.loads(self.req("POST", "/quick/print", {"i": "0"}, ck)[2])
        self.assertFalse(r["ok"])
        self.assertIn("没打印：没设默认打印机", r["text"])
        self.assertTrue((self.d / r["file"]).exists())

    def test_last_ticks_remembered(self):
        ck, _, _ = self.login()
        form = {
            "db": "BONM",
            "machine": ["PG-7006"],
            "item": ["速度 RMS"],
            "period": "latest",
            "decimals": "2",
        }
        self.req("POST", "/preview", form, ck)
        home = self.req("GET", "/", cookie=ck)[2]
        self.assertIn("value='PG-7006' checked", home)
        self.assertNotIn("value='YM-7001' checked", home)
        self.assertIn("value='速度 RMS' checked", home)
        self.assertNotIn("value='HDm' checked", home)

    def test_device_thresholds_saved_and_operator_cannot(self):
        ck, _, _ = self.login()
        th_all = {
            "": {"速度 RMS": {"停机": 7.2}},
            "PG-7006": {"速度 RMS": {"停机": 11}},
        }
        form = {
            "db": "BONM",
            "machine": ["YM-7001", "PG-7006"],
            "item": ["速度 RMS"],
            "title": "表头",
            "decimals": "2",
            "th_all": json.dumps(th_all),
        }
        pv = json.loads(self.req("POST", "/preview", form, ck)[2])
        self.assertIn("停机 7.2", pv["html"])
        self.assertIn("停机 11", pv["html"])
        ui = ui_settings.load()
        self.assertEqual(
            ui["db_device_thresholds"]["BONM"]["PG-7006"]["速度 RMS"],
            {"停机": 11.0},
        )
        self.assertEqual(
            ui_settings.for_device(ui, "YM-7001", "BONM")["速度 RMS"],
            {"停机": 7.2},
        )
        ck2, _, _ = self.login("op", "op-123456")
        self.req(
            "POST",
            "/preview",
            dict(
                form,
                th_all=json.dumps(
                    {"": {}, "PG-7006": {"速度 RMS": {"停机": 1}}}
                ),
            ),
            ck2,
        )
        self.assertEqual(
            ui_settings.load()["db_device_thresholds"]["BONM"]["PG-7006"][
                "速度 RMS"
            ],
            {"停机": 11.0},
        )

    def test_login_lasts_until_logout(self):
        ck, raw, _ = self.login()
        self.assertIn("Max-Age=", raw)
        self.assertIn("常用报告", self.req("GET", "/", cookie=ck)[2])
        self.req("GET", "/logout", cookie=ck)
        self.assertIn("name=password", self.req("GET", "/", cookie=ck)[2])


if __name__ == "__main__":
    unittest.main()
