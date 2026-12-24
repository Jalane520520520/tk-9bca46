"""Edge values and empty states (standards rank 3 and row 2.8, ticket 49).

Each case feeds the app one odd input through its public form handling and
expects a correct value or a Chinese message, never a crash or a wrong value.
The page-script side of 2.8 and 3.3 is tested in the browser by
tests/test_page_script.py (TypedLimits, PeriodLabel: PRs 2 and 5); those skip
without Playwright, so the server side is checked here as well.

Data: the Client's real Database export (tests/real_export.py) and the real Database records
of ticket 34 (tests/real_database.py); a test changes only the one value under test.
"""

import dataclasses
import html
import http.client
import importlib.util
import json
import re
import struct
import sys
import tempfile
import threading
import unittest
import urllib.parse
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import docx
import pypdfium2 as pdfium

from spm_report import config

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from spm_report import auth, decode, output, quick, ui_settings, web, web_state
from spm_report.config import ReportConfig
from spm_report.render_report import WARN, fmt2, table_rows
from tests import real_export
from tests.real_database import SITEDB, open_database
from tests.real_export import DATABASE, MACHINE
from tests.web_support import D, F, make_report, png, preview_data

LIMIT = "th|速度 RMS|预警"
POINT = (
    f"{MACHINE}-10"  # real Readings on both days: 0.0236 (08-11), 0.029 (08-12)
)


def form(**extra):
    return F(db=DATABASE, machine=(MACHINE,), **extra)


def real_velocity(value):
    """The newest real 速度 RMS Reading at POINT, with only its value changed."""
    src = real_export.real_source(tempfile.mkdtemp())
    machine = next(m for m in src.list_machines(DATABASE) if m.no == MACHINE)
    rows = [
        r
        for r in src.readings(DATABASE, machine)
        if r.point_no == POINT and r.technique == "速度 RMS"
    ]
    return dataclasses.replace(
        max(rows, key=lambda r: r.measured_at), value=value
    )


def recorded_keys():
    """(point, time) of every real record ticket 34 recorded from the SITEDB Database."""
    text = "".join(p.read_text() for p in sorted(SITEDB.glob("part_*.tsv")))
    keys = (tuple(ln.split("\t")[::2][:2]) for ln in text.splitlines())
    return list(
        dict.fromkeys(keys)
    )  # one record per (point, time), as ticket 34 reads them


class Server(unittest.TestCase):
    """The real HTTP server on loopback, logged in as admin, over the real export."""

    edit = None

    def setUp(self):
        self.d = Path(tempfile.mkdtemp())
        for target, name, value in (
            (auth, "USERS_PATH", self.d / "users.json"),
            (ui_settings, "PATH", self.d / "ui.json"),
            (quick, "PATH", self.d / "q.json"),
            (quick, "LAST_PATH", self.d / "last.json"),
            (web.Handler, "open_after", False),
            (
                config,
                "load_report",
                lambda: ReportConfig(picture_dir=self.d / "pics"),
            ),
        ):
            p = mock.patch.object(target, name, value)
            p.start()
            self.addCleanup(p.stop)
        auth.set_password("admin", "pw-123456", role="admin")
        old = dict(web_state.STATE)
        self.addCleanup(
            lambda: (web_state.STATE.clear(), web_state.STATE.update(old))
        )
        httpd = web.serve("mock", port=0, open_browser=False)
        self.addCleanup(httpd.shutdown)
        web_state.STATE["source"] = real_export.real_source(self.d, self.edit)
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        self.port = httpd.server_address[1]
        self.ck = ""
        self.ck = self.req(
            "POST", "/login", {"user": "admin", "password": "pw-123456"}
        )[1]

    def req(
        self,
        method,
        path,
        form=None,
        body=None,
        ctype="application/x-www-form-urlencoded",
    ):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=30)
        if form is not None:
            body = urllib.parse.urlencode(form, doseq=True)
        c.request(
            method,
            path,
            body,
            {"Content-Type": ctype, "Cookie": self.ck, "X-Inline": "1"},
        )
        r = c.getresponse()
        out = (
            r.status,
            (r.getheader("Set-Cookie") or "").split(";")[0],
            r.read(),
        )
        c.close()
        return out


class MistypedLimit(Server):
    """2.8 / P-20: a limit typed `4,5` is 4.5; text that is no number keeps the old limit."""

    def setUp(self):
        super().setUp()
        real_export.one_value_changed(
            web_state.STATE["source"], MACHINE, POINT, "速度 RMS", 4.8
        )

    def preview(self, text):
        f = form(title="报告", **{LIMIT: text})
        st, _, body = self.req("POST", "/preview", f)
        self.assertEqual(st, 200)
        return json.loads(body)["html"]

    def saved(self):
        return ui_settings.load()["thresholds"]["速度 RMS"].get("预警")

    def test_a_decimal_comma_is_that_number(self):
        for text in ("4,5", "4，5", "４.５", "4。5", " 4.5 "):
            with self.subTest(text):
                html = self.preview(text)
                self.assertEqual(self.saved(), 4.5)
                self.assertIn(WARN, html)  # 4.80 is over 4.5

    def test_text_that_is_no_number_keeps_the_saved_limit(self):
        for text in ("abc", "4.5 mm/s", "4.5.1", "1,000"):
            with self.subTest(text):
                self.preview("4.6")
                self.preview(text)
                self.assertEqual(self.saved(), 4.6)

    def test_an_empty_box_still_removes_the_limit(self):
        self.preview("4.6")
        self.preview("")
        self.assertIsNone(self.saved())


class LimitsAlwaysTwoDecimals(Server):
    """Jalane 12-18 (replaces 11-26): limits print with two decimals in every mode; the
    Readings follow the decimals setting. Preview, PDF and Word agree."""

    def setUp(self):
        super().setUp()
        real_export.one_value_changed(
            web_state.STATE["source"], MACHINE, POINT, "速度 RMS", 4.8
        )
        self.f = form(
            decimals="0",
            title="报告",
            th_all=json.dumps({"": {"速度 RMS": {"预警": 4.6}}}),
        )

    def made(self, fmt):
        out = self.d / "out"
        out.mkdir(exist_ok=True)
        got, problem = make_report(
            ("admin", "admin"),
            dict(self.f, outdir=[str(out)], fname=["r"], fmt=[fmt]),
        )
        self.assertEqual(problem, "")
        return got[0]

    def test_preview(self):
        h = html.unescape(preview_data(self.f)["html"])
        self.assertIn("预警 4.60", h)
        self.assertIn(
            ">5 <span", h
        )  # the Reading 4.8 as a whole number, marked

    def test_pdf(self):
        doc = pdfium.PdfDocument(str(self.made("pdf")))
        text = "".join(
            doc[i].get_textpage().get_text_range() for i in range(len(doc))
        )
        self.assertIn("预警 4.60", text)

    def test_word(self):
        d = docx.Document(str(self.made("docx")))
        cells = [c.text for t in d.tables for r in t.rows for c in r.cells]
        self.assertIn(
            "预警 4.60", "\n".join([p.text for p in d.paragraphs] + cells)
        )


class IntegerMode(unittest.TestCase):
    """3.1 / P-12: in 整数 mode the alarm is decided on the two-decimal value."""

    def rows(self, value, limit):
        return table_rows(
            [real_velocity(value)],
            ["速度 RMS"],
            decimals=0,
            thresholds={"速度 RMS": {"预警": limit}},
        )

    def test_a_value_over_the_limit_that_rounds_below_it_still_alarms(self):
        rows = self.rows(4.4, 4.2)
        self.assertEqual(rows[0][4], "4 " + WARN)
        self.assertIn("报警统计", [r[0] for r in rows])

    def test_a_value_under_the_limit_that_rounds_above_it_does_not_alarm(self):
        rows = self.rows(4.5, 4.6)
        self.assertEqual(rows[0][4], "5")
        self.assertNotIn("报警统计", [r[0] for r in rows])

    def test_a_value_equal_to_the_limit_alarms(self):
        self.assertEqual(self.rows(4.5, 4.5)[0][4], "5 " + WARN)


class RoundedOnce(unittest.TestCase):
    """3.2 / S-45: a stored value is rounded once, when printed."""

    KEY = ("11", "2024-07-22 17:10:55")  # a real record with 速度Rms 0.28

    def stored(self, v):
        """The real record with only its 速度Rms float32 changed to v, decoded."""
        data = bytearray.fromhex(
            open_database().records("SITEDB", [self.KEY])[self.KEY]
        )
        rec = decode.parse_record(bytes(data))
        at = rec.rpm_at + decode.offsets(rec.family, rec.marker)["速度Rms"]
        struct.pack_into("<f", data, at, v)
        return decode.decode_symcache(bytes(data))["速度Rms"]

    def test_values_next_to_a_rounding_edge(self):
        self.assertEqual(fmt2(self.stored(1.00496), 2), "1.00")
        self.assertEqual(fmt2(self.stored(12.49996), 0), "12")

    def test_ordinary_values_read_back_as_typed(self):
        for v in (4.4, 1500.1, 0.03, 12.5):
            self.assertEqual(self.stored(v), v)

    def test_every_real_record_decodes_to_the_same_number_and_print(self):
        """decode.py now gives the shortest decimal of each float32 instead of round(v, 4):
        on every recorded real record each value is still the stored float32 and prints the
        same at 0 and 2 decimals as before."""
        keys = recorded_keys()
        records = open_database().records("SITEDB", keys)
        self.assertEqual(len(records), len(keys))
        for key, hexed in records.items():
            new = decode.decode_symcache(hexed)
            with mock.patch.object(decode, "_as_typed", lambda v: v):
                raw = decode.decode_symcache(hexed)  # the float32 as stored
            self.assertEqual(new.keys(), raw.keys(), key)
            for name, v in raw.items():
                self.same_number_and_print(key, name, new[name], v)

    def same_number_and_print(self, key, name, new, stored):
        with self.subTest(key=key, value=name):
            self.assertEqual(struct.pack("<f", new), struct.pack("<f", stored))
            for d in (0, 2):  # before: round(v, 4), then printed
                self.assertEqual(fmt2(new, d), fmt2(round(stored, 4), d))


class PeriodWithoutDates(Server):
    """3.3 / P-16: 时间段 with both dates blank gives the newest value (what the page label says)."""

    def test_blank_dates_give_the_newest_value_not_nothing(self):
        real_export.one_value_changed(
            web_state.STATE["source"], MACHINE, POINT, "速度 RMS", 4.0
        )
        for blank in ("", "  "):
            with self.subTest(repr(blank)):
                h = preview_data(
                    form(period="range", date_from=blank, date_to=blank),
                    now=D(2026, 12, 1),
                )["html"]
                self.assertIn(">4.00<", h)


class ThirtyFirstQuickReport(Server):
    """3.4 / S-48: the 31st saved report is refused with a message; nothing is lost."""

    def save(self, n):
        cards = [
            {
                "name": f"报告{i}",
                "db": DATABASE,
                "m": [MACHINE],
                "items": ["速度 RMS"],
            }
            for i in range(n)
        ]
        return json.loads(
            self.req("POST", "/quick/save", {"cards": json.dumps(cards)})[2]
        )

    def test_thirty_are_kept(self):
        self.assertTrue(self.save(quick.MAX_CARDS)["ok"])
        self.assertEqual(len(quick.load()), quick.MAX_CARDS)

    def test_the_thirty_first_is_refused_with_text_and_the_list_is_unchanged(
        self,
    ):
        self.save(quick.MAX_CARDS)
        r = self.save(quick.MAX_CARDS + 1)
        self.assertFalse(r["ok"])
        self.assertIn("30", r["text"])
        self.assertEqual(len(quick.load()), quick.MAX_CARDS)


class PrintersJustAfterBoot(unittest.TestCase):
    """3.5 / S-52: one second after Windows starts, the printer list is asked for, not cached empty."""

    def test_the_first_call_asks_windows(self):
        spec = importlib.util.spec_from_file_location(
            "spm_output_fresh", output.__file__
        )
        fresh = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(
            fresh
        )  # the module as it is when the app starts
        ps = SimpleNamespace(
            stdout=json.dumps([{"Name": "HP", "Default": True}]).encode()
        )
        with (
            mock.patch.object(fresh, "IS_WIN", True),
            mock.patch.object(fresh.time, "monotonic", return_value=1.0),
            mock.patch.object(
                fresh.subprocess, "run", side_effect=lambda *a, **k: ps
            ),
        ):
            self.assertEqual(fresh.printers(), ["HP"])


class SlashInMachineNumber(Server):
    """3.6 / P-22: machine `P-1/2` can have a picture: stored and shown."""

    @staticmethod
    def edit(name, text):  # the real Machine YM-7001 numbered P-1/2
        return re.sub(r"YM-7001(?!A)", "P-1/2", text)

    def upload(self, machine):
        b = "----spmedge"
        body = (
            (
                f'--{b}\r\nContent-Disposition: form-data; name="machine"\r\n\r\n{machine}\r\n'
                f'--{b}\r\nContent-Disposition: form-data; name="db"\r\n\r\n{DATABASE}\r\n'
                f'--{b}\r\nContent-Disposition: form-data; name="picture"; filename="a.png"\r\n'
                "Content-Type: image/png\r\n\r\n"
            ).encode()
            + png(2, 2)
            + f"\r\n--{b}--\r\n".encode()
        )
        return json.loads(
            self.req(
                "POST",
                "/pictures/upload",
                body=body,
                ctype=f"multipart/form-data; boundary={b}",
            )[2]
        )

    def test_stored_and_shown(self):
        r = self.upload("P-1/2")
        self.assertTrue(r["ok"], r)
        st, _, got = self.req(
            "GET",
            "/picture?"
            + urllib.parse.urlencode({"m": "P-1/2", "db": DATABASE}),
        )
        self.assertEqual((st, got), (200, png(2, 2)))

    def test_a_name_that_is_no_machine_writes_nothing(self):
        self.assertFalse(self.upload("../evil")["ok"])
        self.assertEqual(list(self.d.rglob("*evil*")), [])


if __name__ == "__main__":
    unittest.main()
