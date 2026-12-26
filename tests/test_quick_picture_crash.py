"""Ticket 43: checks for four done requirements, through the web interface.

26 a saved Quick report reprints with the same Machines, Period, Items and decimals;
28 png and jpg are accepted as a Point picture, another format gets a clear message;
29 each ticked Machine has its own picture box, and its picture lands on its first page;
41 the click that crashed the app at the Site (phone call 11-15) no longer crashes.

Data: the Client's real Database export (tests/real_export.py) behind the app's own server
(tests/live_app.py). 41 is the exception: the crash was in the SQL Server driver, so it
replays through the app's SqlSource over a stand-in driver (see SiteCrashReplay).
"""

from __future__ import annotations

import datetime
import io
import json
import re
import threading
import time
from pathlib import Path
from unittest import mock

import pypdfium2 as pdfium
import pypdfium2.raw as pdfium_c
from PIL import Image

from spm_report.render_word import find_picture
from spm_report.sources.sql import SqlSource, load_queries
from spm_report.web_handler import FAULT_MESSAGE
from tests import sql_support
from tests.live_app import LiveApp, pdf_text
from tests.real_export import DATABASE, MACHINE

SECOND_MACHINE = (
    "PG-7006"  # a second Machine of the export, with its own Readings
)
WRONG_FORMAT = "请选择图片文件（PNG、JPG、BMP、GIF、TIF）"


def picture(kind: str, size) -> bytes:
    out = io.BytesIO()
    Image.effect_noise(size, 60).convert("RGB").save(out, kind)
    return out.getvalue()


def pdf_pages(path: Path):
    """[(text, [(width, height) of each picture])] for each page of a PDF."""
    pdf = pdfium.PdfDocument(path.read_bytes())
    pages = []
    for page in pdf:
        sizes = [
            tuple(obj.get_px_size())
            for obj in page.get_objects(filter=[pdfium_c.FPDF_PAGEOBJ_IMAGE])
        ]
        pages.append((page.get_textpage().get_text_range(), sizes))
    return pages


def report_text(path: Path) -> str:
    return pdf_text(path.read_bytes())


def without_print_time(text: str) -> str:
    """The Report text without its 打印时间 line: two Reports made a minute apart differ only there."""
    return re.sub(r"打印时间：[0-9: -]+", "", text)


class QuickReportReprints(LiveApp):
    """26: a Quick report, saved once, prints what the page prints for the same choices."""

    def save_card(self, **card) -> None:
        card = {
            "name": "两台",
            "db": DATABASE,
            "m": [MACHINE, SECOND_MACHINE],
            **card,
        }
        got = self.req(
            "POST", "/quick/save", {"cards": json.dumps([card])}, "admin"
        )
        self.assertTrue(json.loads(got.text)["ok"], got.text)

    def quick_print(self) -> Path:
        got = json.loads(
            self.req("POST", "/quick/print", {"i": "0"}, "admin").text
        )
        self.assertTrue(got["ok"], got)
        return self.d / "out" / got["file"]

    def page_report(self, form: dict) -> Path:
        before = set((self.d / "out").iterdir())
        got = self.req(
            "POST",
            "/generate",
            {
                "db": DATABASE,
                "machine": [MACHINE, SECOND_MACHINE],
                "fmt": "pdf",
                **form,
            },
            "admin",
        )
        self.assertIn("已生成 2 台设备", got.text)
        (made,) = set((self.d / "out").iterdir()) - before
        return made

    def test_a_saved_card_reprints_after_a_restart_as_the_page_prints_it(self):
        self.save_card(items=["速度 RMS", "HDm"], period="latest", decimals="0")
        self.start(restart=True)  # saved means it outlives the program
        first, again = (
            report_text(self.quick_print()),
            report_text(self.quick_print()),
        )
        by_hand = report_text(
            self.page_report(
                {
                    "item": ["速度 RMS", "HDm"],
                    "period": "latest",
                    "decimals": "0",
                }
            )
        )
        self.assertEqual(without_print_time(first), without_print_time(by_hand))
        self.assertEqual(without_print_time(again), without_print_time(first))
        for machine in (MACHINE, SECOND_MACHINE):
            self.assertIn(f"设备编号：{machine}", first)

    def test_the_cards_decimals_are_the_ones_printed(self):
        self.save_card(items=["速度 RMS"], period="latest", decimals="0")
        printed = without_print_time(report_text(self.quick_print()))
        two_decimals = self.page_report(
            {"item": "速度 RMS", "period": "latest", "decimals": "2"}
        )
        self.assertNotEqual(
            printed, without_print_time(report_text(two_decimals))
        )
        self.assertNotRegex(printed, r"速度 RMS mm/sec \d+\.\d")

    def test_the_cards_items_are_the_only_ones_printed(self):
        self.save_card(items=["HDm"], period="latest", decimals="2")
        printed = report_text(self.quick_print())
        self.assertIn("HDm", printed)
        self.assertNotIn("速度 RMS", printed)

    def test_a_saved_period_of_days_reprints_the_same_days_and_times(self):
        """A two-day period keeps its length and ends today (quick.card_request); on the day
        it was saved, its last day, it prints the very days and times it was saved with."""
        period = {
            "period": "range",
            "from": "2026-08-11",
            "to": "2026-08-12",
            "with_time": True,
            "time_from": "13:20",
            "time_to": "15:20",
        }
        self.save_card(items=["速度 RMS"], decimals="2", **period)
        with mock.patch(
            "spm_report.clock.today", lambda: datetime.date(2026, 8, 12)
        ):
            printed = report_text(self.quick_print())
        by_hand = self.page_report(
            {
                "item": "速度 RMS",
                "decimals": "2",
                "period": "range",
                "date_from": "2026-08-11",
                "date_to": "2026-08-12",
                "with_time": "1",
                "time_from": "13:20",
                "time_to": "15:20",
            }
        )
        self.assertEqual(
            without_print_time(printed),
            without_print_time(report_text(by_hand)),
        )
        self.assertIn("2026-08-11 13:51", printed)  # inside the times
        self.assertNotIn("2026-08-11 13:06", printed)  # before 13:20


class PictureFormats(LiveApp):
    """28: the picture box takes png and jpg; any other file gets a clear message."""

    def upload(self, machine: str, filename: str, data: bytes) -> dict:
        return json.loads(
            self.upload_picture(DATABASE, machine, filename, data, "admin").text
        )

    def saved_picture(self, machine: str):
        return find_picture(self.d / "pics", machine, DATABASE)

    def test_png_and_jpg_are_accepted(self):
        for filename, kind in (
            ("测点.png", "PNG"),
            ("测点.jpg", "JPEG"),
            ("测点.JPEG", "JPEG"),
        ):
            with self.subTest(filename):
                got = self.upload(MACHINE, filename, picture(kind, (40, 30)))
                self.assertEqual(
                    (got["ok"], got["text"]),
                    (True, f"{MACHINE} 的测点图已保存"),
                )
                self.assertEqual(
                    self.saved_picture(MACHINE).suffix,
                    Path(filename).suffix.lower(),
                )

    def test_another_format_gets_a_clear_message_and_nothing_is_saved(self):
        for filename, data in (
            ("说明.pdf", b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n"),
            ("说明.txt", "不是图片".encode()),
            ("测点.webp", picture("WEBP", (40, 30))),
            ("测点", picture("PNG", (40, 30))),  # no extension at all
        ):
            with self.subTest(filename):
                got = self.upload(MACHINE, filename, data)
                self.assertEqual(
                    (got["ok"], got["text"]), (False, WRONG_FORMAT)
                )
                self.assertIsNone(self.saved_picture(MACHINE))

    def test_a_wrong_format_leaves_the_picture_already_there(self):
        png = picture("PNG", (40, 30))
        self.upload(MACHINE, "测点.png", png)
        self.upload(MACHINE, "说明.pdf", b"%PDF-1.4\n")
        self.assertEqual(self.saved_picture(MACHINE).read_bytes(), png)

    def test_the_picker_offers_only_pictures(self):
        page = self.req("GET", "/", who="admin").text
        self.assertIn("id=picker accept='image/*'", page)


class PictureBoxPerMachine(LiveApp):
    """29: every Machine on the page has its own picture box; its picture is printed on its
    own first page and on no other page."""

    def test_every_machine_has_its_own_picture_box(self):
        got = json.loads(
            self.req("POST", "/devices", {"db": DATABASE}, "admin").text
        )
        boxes = re.findall(
            r"class='thumb[^']*' data-no='([^']+)'", got["devices"]
        )
        machines = [m.no for m in self.src.list_machines(DATABASE)]
        self.assertEqual(sorted(boxes), sorted(machines))
        self.assertEqual(len(boxes), len(set(boxes)))

    def test_each_picture_lands_on_its_machines_first_page_only(self):
        sizes = {
            MACHINE: (40, 30),
            SECOND_MACHINE: (30, 40),
        }  # told apart by their shape
        for machine, filename, kind in (
            (MACHINE, "a.png", "PNG"),
            (SECOND_MACHINE, "b.jpg", "JPEG"),
        ):
            self.upload_picture(
                DATABASE,
                machine,
                filename,
                picture(kind, sizes[machine]),
                "admin",
            )
        items = re.findall(
            r"name=item value='([^']+)'(?: checked)?>",  # not the ones without data
            json.loads(
                self.req("POST", "/devices", {"db": DATABASE}, "admin").text
            )["items"],
        )
        got = self.req(
            "POST",
            "/generate",
            {
                "db": DATABASE,
                "machine": [
                    "YM-7001",
                    MACHINE,
                    SECOND_MACHINE,
                ],  # YM-7001 has no picture
                "item": items,  # every item, so a Machine runs over more pages
                "period": "range",
                "date_from": "2026-08-11",
                "date_to": "2026-08-12",
                "fmt": "pdf",
            },
            "admin",
        )
        self.assertIn("已生成 3 台设备", got.text)
        (made,) = (self.d / "out").iterdir()
        pages = pdf_pages(made)
        owner = None
        seen = {}
        for text, pictures in pages:
            machine_heading = re.search(r"设备编号：(\S+)", text)
            if machine_heading:
                owner = machine_heading.group(1)
            seen.setdefault(owner, []).append((bool(machine_heading), pictures))
        self.assertEqual(set(seen), {"YM-7001", MACHINE, SECOND_MACHINE})
        self.assertTrue(
            any(len(p) > 1 for p in seen.values()), "no Machine ran over a page"
        )
        for machine, machine_pages in seen.items():
            with self.subTest(machine):
                (is_first, on_first), *later = machine_pages
                self.assertTrue(is_first)
                expected = [sizes[machine]] if machine in sizes else []
                self.assertEqual(on_first, expected)
                self.assertEqual([p for _, p in later if p], [])


class OneQueryAtATimeDriver(sql_support.FakePyodbc):
    """A stand-in for the SQL Server driver with the flaw the Site hit: two queries on one
    connection at the same moment bring the whole program down. Here the moment is recorded
    in `crashes` instead, and each query takes a little while so requests can meet."""

    def __init__(self, answers):
        super().__init__(answers)
        self.crashes = []
        self.busy = {}
        self.guard = threading.Lock()

    def connect(self, text, autocommit=None, timeout=None):
        conn = super().connect(text, autocommit, timeout)
        conn.cursor = lambda: TimedCursor(conn)
        return conn


class TimedCursor(sql_support.FakeCursor):
    def execute(self, query, params=()):
        driver = self.conn.driver
        with driver.guard:
            driver.busy[id(self.conn)] = driver.busy.get(id(self.conn), 0) + 1
            if driver.busy[id(self.conn)] > 1:
                driver.crashes.append((self.conn.database, query))
        try:
            time.sleep(0.02)
            return super().execute(query, params)
        finally:
            with driver.guard:
                driver.busy[id(self.conn)] -= 1


class SiteCrashReplay(LiveApp):
    """41: 「点一下就崩溃了」 (phone call 11-15). The Site's steps were never written down; the
    owner's note on the requirement names the cause, fixed 11-03 (commit d0ab22389): opening the
    page sends several requests at once, they shared one Database connection, and the real
    driver took the process down. This replays those requests at once against the app's own
    SqlSource and checks that no two queries meet on a connection and every request is answered."""

    def setUp(self):
        queries = load_queries()
        self.driver = OneQueryAtATimeDriver(
            {
                queries["databases"]: (["name"], [(DATABASE,)]),
                queries["old_table"]: (["id"], [(None,)]),
                queries["machines"]: (
                    ["machine_no", "machine_name"],
                    [(MACHINE, "分配箱"), (SECOND_MACHINE, "熔融泵齿轮箱")],
                ),
            }
        )
        patch = sql_support.use(self.driver)
        patch.start()
        self.addCleanup(patch.stop)
        super().setUp()

    def make_source(self, folder: Path):
        return SqlSource(sql_support.remote_settings())

    def test_the_requests_of_opening_the_page_at_once_do_not_crash(self):
        form = {
            "db": DATABASE,
            "machine": [MACHINE, SECOND_MACHINE],
            "item": "速度 RMS",
        }
        clicks = [
            ("GET", "/", None),
            ("POST", "/devices", {"db": DATABASE}),
            ("POST", "/estimate", form),
            ("POST", "/preview", form),
        ] * 3
        start = threading.Barrier(len(clicks))
        replies = [None] * len(clicks)

        def click(i, method, path, data):
            start.wait()
            replies[i] = self.req(method, path, data, "admin")

        threads = [
            threading.Thread(target=click, args=(i, *c))
            for i, c in enumerate(clicks)
        ]
        for t in threads:
            t.start()
        for t in threads:
            t.join(60)
        # without queries reaching the driver, no crash could have been seen
        self.assertGreater(len(self.driver.log), len(clicks))
        self.assertEqual(self.driver.crashes, [])
        # the app's error page also comes back as 200: answered means neither
        self.assertEqual(
            [(r.status, FAULT_MESSAGE in r.text) for r in replies],
            [(200, False)] * len(clicks),
        )
