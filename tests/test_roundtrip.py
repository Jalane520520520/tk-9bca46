"""What the app writes, it reads back the same (ticket 48; standards rank 2, rows 2.1, 2.3, 2.4, 2.5, 2.7).

Every check goes through the running web app: it saves on one request and reads back on the
next, the way a browser does. Faults already fixed before this file, with the PR that fixed them:
the ; } = password (PR 7, ticket 20), slash dates in a saved Quick report (PR 13, ticket 27),
decimals in a saved Quick report (PR 14, ticket 28).

The Database is a slice of the Client's real export (tests/real_export.py); a test changes only
the one value under test.
"""

import datetime
import html
import http.client
import json
import re
import tempfile
import threading
import unittest
import urllib.parse
from pathlib import Path
from unittest import mock

from spm_report import (
    auth,
    config,
    quick,
    ui_settings,
    web,
    web_post_report,
    web_state,
)
from spm_report.config import ReportConfig
from spm_report.config import load_report as read_report_file
from spm_report.config import load_settings as read_settings_file
from spm_report.config import save_db_settings as write_db_settings
from spm_report.render_report import ITEMS, WARN
from spm_report.sources import sql
from tests import real_export
from tests.real_export import DATABASE, DAY_1, DAY_2, MACHINE
from tests.test_upload_alldb import PNG

TODAY = datetime.date.today()


class RoundTrip(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp())
        self.ini = self.d / "settings.ini"
        self.ini.write_text("[数据源]\n类型 = mock\n", encoding="utf-8")
        for target, name, value in (
            (auth, "USERS_PATH", self.d / "users.json"),
            (ui_settings, "PATH", self.d / "ui.json"),
            (ui_settings, "REPORT_DB_PATH", self.d / "report_db.json"),
            (quick, "PATH", self.d / "q.json"),
            (quick, "LAST_PATH", self.d / "last.json"),
            (
                config,
                "load_report",
                lambda: ReportConfig(picture_dir=self.d / "pics"),
            ),
            (web, "load_settings", lambda: read_settings_file(self.ini)),
            (config, "load_settings", lambda: read_settings_file(self.ini)),
            (
                config,
                "save_db_settings",
                lambda v: write_db_settings(v, self.ini),
            ),
            (web_post_report, "print_file", lambda p, printer="": (True, "")),
            (web.Handler, "open_after", False),
        ):
            p = mock.patch.object(target, name, value)
            p.start()
            self.addCleanup(p.stop)
        auth.set_password("admin", "pw-123456", role="admin")
        auth.set_password("op", "op-123456", role="operator")
        old = dict(web_state.STATE)
        self.addCleanup(
            lambda: (web_state.STATE.clear(), web_state.STATE.update(old))
        )
        self.httpd = web.serve("mock", port=0, open_browser=False)
        self.addCleanup(self.httpd.shutdown)
        web_state.STATE["source"] = real_export.real_source(self.d)
        web_state.STATE["settings"].output_dir = self.d / "out"
        web_state.STATE.pop("made", None)
        self.port = self.httpd.server_address[1]
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()
        self.admin = self.login("admin", "pw-123456")

    def req(self, method, path, form=None, cookie="", body=None, headers=None):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=30)
        if form is not None:
            body = urllib.parse.urlencode(form, doseq=True)
            headers = {"Content-Type": "application/x-www-form-urlencoded"}
        c.request(method, path, body, dict(headers or {}, Cookie=cookie))
        r = c.getresponse()
        out = (
            r.status,
            (r.getheader("Set-Cookie") or "").split(";")[0],
            r.read(),
        )
        c.close()
        return out

    def login(self, user, pw):
        return self.req("POST", "/login", {"user": user, "password": pw})[1]

    def home(self, cookie=None):
        return self.req("GET", "/", cookie=cookie or self.admin)[2].decode(
            "utf-8"
        )

    def preview(self, cookie=None, **form):
        form = dict(
            {"db": DATABASE, "machine": MACHINE, "item": "速度 RMS"}, **form
        )
        got = self.req("POST", "/preview", form, cookie or self.admin)[2]
        return json.loads(got)["html"]

    @staticmethod
    def field(page, name):
        m = re.search(rf"name='?{re.escape(name)}'? [^>]*value='([^']*)'", page)
        assert m, f"no field {name}"
        return html.unescape(m.group(1))


class Dates(RoundTrip):
    """Row 2.1: the page writes yyyy/mm/dd, Quick reports and stored choices once wrote yyyy-mm-dd."""

    def test_slash_and_dash_days_print_the_same_rows(self):
        slash = self.preview(
            period="range",
            date_from=DAY_1.replace("-", "/"),
            date_to=DAY_1.replace("-", "/"),
        )
        dash = self.preview(period="range", date_from=DAY_1, date_to=DAY_1)
        other_day = self.preview(period="range", date_from=DAY_2, date_to=DAY_2)
        self.assertEqual(slash, dash)
        self.assertNotEqual(slash, other_day)

    def test_the_days_shown_after_a_reload_print_the_same_rows(self):
        first = self.preview(period="range", date_from=DAY_1, date_to=DAY_2)
        page = self.home()
        shown = (self.field(page, "date_from"), self.field(page, "date_to"))
        self.assertEqual(
            shown, (DAY_1.replace("-", "/"), DAY_2.replace("-", "/"))
        )
        again = self.preview(
            period="range", date_from=shown[0], date_to=shown[1]
        )
        self.assertEqual(again, first)

    def test_a_quick_report_saved_with_slash_days_keeps_its_length(
        self,
    ):  # PR 13
        card = {
            "name": "六天",
            "db": DATABASE,
            "m": [MACHINE],
            "items": ["速度 RMS"],
            "period": "range",
            "from": "2026/11/01",
            "to": "2026/11/06",
        }
        self.req(
            "POST", "/quick/save", {"cards": json.dumps([card])}, self.admin
        )
        got = json.loads(
            self.req("POST", "/quick/print", {"i": "0"}, self.admin)[2]
        )
        start = TODAY - datetime.timedelta(days=5)
        self.assertEqual(
            (got["range"]["date_from"], got["range"]["date_to"]),
            (f"{start:%Y/%m/%d}", f"{TODAY:%Y/%m/%d}"),
        )


class Decimals(RoundTrip):
    """Row 2.4: decimals survive a save and a reload."""

    def test_a_quick_report_saved_with_whole_numbers_reloads_with_whole_numbers(
        self,
    ):  # PR 14
        card = {
            "name": "整数",
            "db": DATABASE,
            "m": [MACHINE],
            "items": ["速度 RMS"],
            "decimals": "0",
        }
        self.req(
            "POST", "/quick/save", {"cards": json.dumps([card])}, self.admin
        )
        page = self.home()
        cards = json.loads(
            re.search(r"var CARDS = (\[.*?\]), DEF_ITEMS", page).group(1)
        )
        self.assertEqual(cards[0]["decimals"], "0")
        self.assertEqual(quick.card_form(cards[0])["decimals"], ["0"])

    def test_whole_numbers_print_the_value_rounded_once(self):
        real_export.one_value_changed(
            web_state.STATE["source"], MACHINE, f"{MACHINE}-10", "速度 RMS", 9.9
        )
        got = self.preview(decimals="0")
        self.assertIn(
            ">10<", got
        )  # the newest Reading, changed to 9.9, as a whole number
        self.assertNotIn("9.90", got)
        self.assertIn("9.90", self.preview(decimals="2"))


class AlarmValues(RoundTrip):
    """Rows 2.4 and 2.7: Alarm values survive a save and a reload; a fresh install has none."""

    def shown_limits(self, page):
        out = {}
        for label, _ in ITEMS:
            for lv in ui_settings.LEVELS:
                text = self.field(page, f"th|{label}|{lv}")
                if text:
                    out.setdefault(label, {})[lv] = float(text)
        return out

    def test_a_fresh_install_has_no_alarm_values(self):
        self.assertEqual(
            ui_settings.load()["thresholds"],
            {label: {} for label in ("HDm", "HDc", "速度 RMS")},
        )
        self.assertEqual(self.shown_limits(self.home()), {})

    def test_the_shipped_report_settings_hold_no_alarm_numbers(self):
        root = Path(__file__).resolve().parent.parent
        for ini in (root / "report.ini", root / "ci" / "app" / "report.ini"):
            with self.subTest(ini=str(ini.relative_to(root))):
                self.assertEqual(read_report_file(ini).limits, [])

    def test_a_report_from_a_fresh_install_has_no_warning_mark_until_the_admin_enters_one(
        self,
    ):
        self.assertNotIn(WARN, self.preview())
        self.preview(  # the real newest Reading at YM-7001A-04 is 0.0357
            title="表头", th_all=json.dumps({"": {"速度 RMS": {"停机": 0.03}}})
        )
        self.assertIn(WARN, self.preview())

    def test_alarm_values_read_back_exactly_after_a_reload(self):
        typed = {
            "速度 RMS": {"正常": 0.1, "预警": 12.345678, "停机": 1234567.25},
            "HDm": {"预警": 4.5},
        }
        self.preview(title="表头", th_all=json.dumps({"": typed}))
        page = self.home()
        self.assertEqual(self.shown_limits(page), typed)
        resent = {
            f"th|{label}|{lv}": self.field(page, f"th|{label}|{lv}")
            for label, _ in ITEMS
            for lv in ui_settings.LEVELS
        }
        self.preview(title="表头", **resent)
        self.assertEqual(
            {k: v for k, v in ui_settings.load()["thresholds"].items() if v},
            typed,
        )


class Pictures(RoundTrip):
    """Row 2.3: a picture saved through the "all Databases" path is the one its Report shows.

    The real export holds one Database, so a Machine found in another Database is not checked
    here (it needs a recorded second Database).
    """

    def upload(self, machine, db):
        b = "----spmtest"
        body = (
            (
                f'--{b}\r\nContent-Disposition: form-data; name="machine"\r\n\r\n{machine}\r\n'
                f'--{b}\r\nContent-Disposition: form-data; name="db"\r\n\r\n{db}\r\n'
                f'--{b}\r\nContent-Disposition: form-data; name="picture"; filename="a.png"\r\n'
                "Content-Type: image/png\r\n\r\n"
            ).encode()
            + PNG
            + f"\r\n--{b}--\r\n".encode()
        )
        got = self.req(
            "POST",
            "/pictures/upload",
            body=body,
            cookie=self.admin,
            headers={
                "Content-Type": f"multipart/form-data; boundary={b}",
                "X-Inline": "1",
            },
        )
        return json.loads(got[2])

    def shows_picture(self, machine, db):
        return "<img src='/picture" in self.preview(db=db, machine=machine)

    def test_a_picture_for_the_page_database_is_shown_in_its_report(self):
        self.assertTrue(self.upload(MACHINE, DATABASE)["ok"])
        self.assertTrue(self.shows_picture(MACHINE, DATABASE))
        self.assertFalse(self.shows_picture("YM-7001", DATABASE))
        self.assertEqual(
            self.req(
                "GET", f"/picture?m={MACHINE}&db={DATABASE}", cookie=self.admin
            )[2],
            PNG,
        )

    def test_a_picture_sent_with_no_database_is_shown_in_the_machines_report(
        self,
    ):
        self.assertTrue(self.upload("YM-7001", "")["ok"])
        self.assertTrue(self.shows_picture("YM-7001", DATABASE))


class Passwords(RoundTrip):
    """Row 2.5: a SQL password with ; } = is saved, read back and sent to the driver unchanged (PR 7)."""

    @staticmethod
    def braced(text, i):  # "}}" inside braces is one "}"
        val = ""
        while not (text[i] == "}" and text[i + 1 : i + 2] != "}"):
            val += text[i]
            i += 2 if text[i] == "}" else 1
        return val, i + 1

    @classmethod
    def read_back(cls, text):  # the ODBC reading, after PR 7's test
        out, i = {}, 0
        while i < len(text):
            j = text.index("=", i)
            key, i = text[i:j], j + 1
            if text[i : i + 1] == "{":
                val, i = cls.braced(text, i + 1)
            else:
                k = text.find(";", i)
                k = len(text) if k < 0 else k
                val, i = text[i:k], k
            out[key] = val
            i += 1
        return out

    def test_the_saved_password_reaches_the_driver_unchanged(self):
        # No driver here, so no 测试连接 (the page saves only after a test that connects):
        # the page's own save and load of settings.ini, then sql.connection_string, which is
        # exactly the text the driver is given.
        for pw in ("p;q", "a}b", "x=y", "{p;q}}=r", " pad ", "100%;}=;"):
            with self.subTest(pw=pw):
                write_db_settings(
                    {
                        "模式": "远端",
                        "主机": "10.1.2.3",
                        "端口": "",
                        "登录方式": "sql",
                        "账号": "reader",
                        "密码": pw,
                    },
                    self.ini,
                )
                got = self.read_back(
                    sql.connection_string(
                        read_settings_file(self.ini),
                        DATABASE,
                        "ODBC Driver 18 for SQL Server",
                    )
                )
                self.assertEqual((got["UID"], got["PWD"]), ("reader", pw))


class WordLimits(unittest.TestCase):
    """Row 2.7: a Word Report from a fresh install prints no empty 振动限值 line."""

    def word_text(self, cfg):
        import dataclasses

        import docx

        from spm_report import render_word

        d = Path(tempfile.mkdtemp())
        src = real_export.real_source(d)
        machine = next(
            m for m in src.list_machines(DATABASE) if m.no == MACHINE
        )
        cfg = dataclasses.replace(cfg, picture_dir=d / "pics")
        out = render_word.build(
            machine, src.readings(DATABASE, machine), cfg, d / "r.docx"
        )
        doc = docx.Document(str(out))
        cells = [c.text for t in doc.tables for r in t.rows for c in r.cells]
        return "\n".join([p.text for p in doc.paragraphs] + cells)

    def test_a_fresh_install_prints_no_limits_line(self):
        shipped = read_report_file(
            Path(__file__).resolve().parents[1] / "report.ini"
        )
        self.assertEqual(shipped.limits, [])
        self.assertNotIn("振动限值", self.word_text(shipped))

    def test_limits_the_admin_typed_are_printed(self):
        import dataclasses

        shipped = read_report_file(
            Path(__file__).resolve().parents[1] / "report.ini"
        )
        typed = dataclasses.replace(shipped, limits=["正常 <4.5 mm/s"])
        self.assertIn("振动限值（Vrms）：正常 <4.5 mm/s", self.word_text(typed))


if __name__ == "__main__":
    unittest.main()
