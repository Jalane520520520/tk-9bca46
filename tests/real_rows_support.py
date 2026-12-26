"""Rows per Measuring point, read from the Client's real records (ticket 38).

Every SymCache record here is a real one of the SITEDB Database, read through
tests/real_database.py (the factory server, or its recorded copy of 2026-12-14).
The app's own SqlSource reads them from the in-memory tables of
tests/rows_per_point_support.py, stored as the Database stores them: the
assignment, time and setup name are taken from each record. The recording holds
records only, so the rows around them (the Machine A-0001, its Measuring points'
numbers and names, the bearing temperature Reading of A-0001-04) are the fewest
the queries need; ticket 38's PR lists them.

A test that needs a record the Database lacks changes one value of a real one:
stored_as(marker) says which values a record stores, damaged() breaks it.
"""

from __future__ import annotations

import functools
import html
import re
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import pypdf
from docx import Document

from spm_report import decode, web_form, web_preview, web_state
from spm_report.config import load_report
from spm_report.render_pdf import build_pdf
from spm_report.render_report import (
    ReportOptions,
    build_report,
    estimate_report_pages,
    table_rows,
)
from tests.real_database import open_database
from tests.rows_per_point_support import add_point, form
from tests.rows_per_point_support import source as tables
from tests.web_support import preview_data

DATABASE = "SITEDB"
MACHINE_NO = "A-0001"

# Real records: (MpktInt in SITEDB, 'YYYY-MM-DD hh:mm:ss') and what they hold.
SHOCK_NEW = ("1", "2024-07-23 11:12:23")  # 高清冲击脉冲: HDm 35.4, HDc 6.5
SHOCK_OLD = ("1", "2024-07-23 11:07:23")  # HDm 35.0, HDc 6.4
SPEED_NEW = ("10", "2024-07-22 15:47:36")  # 振动速度: 速度Rms 0.3484
SPEED_OLD = ("10", "2024-07-22 15:07:17")  # 速度Rms 0.335
ENVELOPE_NEW = ("10", "2024-07-22 16:30:56")  # 高清包络: HDrp 21.2
ENVELOPE_OLD = ("10", "2024-07-22 16:25:51")  # HDrp 21.3
ORDERS_51 = ("51", "2024-07-23 10:07:57")  # 100 阶次 (高清包络): HDrp 35.6
SPEED_11 = ("11", "2024-07-23 09:53:03")  # 速度Rms 0.2509
ENVELOPE_11 = ("11", "2024-07-23 09:52:50")  # HDrp 23.2
SHOCK_11 = ("11", "2024-07-23 09:56:51")  # HDm 33.8, HDc 17.8
SHOCK_11_OLD = ("11", "2024-07-22 17:13:07")  # HDm 33.8, HDc 20.4
SPEED_107 = ("107", "2025-02-28 09:09:53")  # 1000 Hz: 速度Rms 3.365
SHOCK_107 = ("107", "2025-02-28 09:09:15")  # 100 阶次, 800 线数: HDm 20.6

# Measuring point n of A-0001 holds the records of one real Measuring point; 6 has none.
SITE = {
    1: [SHOCK_OLD, SHOCK_NEW],
    2: [SPEED_NEW, SPEED_OLD, ENVELOPE_NEW, ENVELOPE_OLD],
    3: [ORDERS_51],
    4: [SPEED_11, ENVELOPE_11, SHOCK_11, SHOCK_11_OLD],
    5: [SPEED_107, SHOCK_107],
    6: [],
}
TEMPERATURE = (4, "2024-07-17 10:23:00", 30.9)
HDM_ONLY = bytes.fromhex(
    "0001000902"
)  # the marker of a record storing HDm, not HDc


@functools.lru_cache(maxsize=1)
def _recorded():
    """Every record this module names, read in one query."""
    keys = [k for keys in SITE.values() for k in keys]
    rows = open_database().records(DATABASE, keys)
    missing = set(keys) - set(rows)
    if missing:
        raise LookupError(f"not in the real Database: {sorted(missing)}")
    return {k: bytes.fromhex(v) for k, v in rows.items()}


def real(key) -> bytes:
    return _recorded()[key]


def stored_as(key, marker: bytes) -> bytes:
    """The real record with only its marker (which values it stores) changed."""
    data = bytearray(real(key))
    rec = decode.parse_record(bytes(data))
    data[rec.rpm_at - len(marker) : rec.rpm_at] = marker
    return bytes(data)


def damaged(key) -> bytes:
    """The real record with its marker overwritten: its time reads, its values do not."""
    return stored_as(key, bytes.fromhex("ffffffffff"))


def at(key) -> str:
    """The time a Report prints for a record."""
    return key[1][:16]


def source(site=None, temperature=TEMPERATURE, old_table=True):
    """The app's SqlSource over site {point of A-0001: [real record key, or record bytes]}."""
    src = tables({}, temperature=None, old_table=old_table)
    for point, records in (SITE if site is None else site).items():
        add_point(
            src,
            point,
            f"   {MACHINE_NO}",
            f"{MACHINE_NO}-0{point}",
            [real(r) if isinstance(r, tuple) else r for r in records],
            temperature=(
                temperature[1:]
                if temperature and temperature[0] == point
                else None
            ),
            name=f"测点0{point}",
        )
    return src


def form_at(items, day, time_from, time_to):
    """A period of one day between two clock times."""
    return dict(
        form(items, day, day),
        with_time=["1"],
        time_from=[time_from],
        time_to=[time_to],
    )


def preview_rows(page):
    """The preview's table rows as text, column by column, without the table heads."""
    lines = {}
    for n, sheet in enumerate(page.split("<div class=sheet")[1:]):
        for top, left, text in re.findall(
            r"<div class='' style='top:([\d.]+)cm;left:([\d.]+)cm;[^']*'>(.*?)</div>",
            sheet,
        ):
            text = html.unescape(re.sub("<[^>]+>", "", text))
            if not text.startswith("设备编号"):
                lines.setdefault((n, float(top)), {})[float(left)] = text
    return [
        [line.get(round(x, 3), "") for x in web_preview._COL_X]
        for _, line in sorted(lines.items())
    ]


class RowsReport(unittest.TestCase):
    """report() makes the preview, Word, PDF and page count of a form and checks they agree."""

    def report(self, f, src=None):
        src = src or source()
        with patch.dict(web_state.STATE, {"source": src}):
            picked, problem = web_form.selection(f)
            self.assertEqual(problem, "")
            page = preview_data(f)
            estimate = web_form.estimate_text(f)["total"]
        devices, items, decimals, every, th = (
            picked.devices,
            picked.items,
            picked.decimals,
            picked.shows_every_reading,
            picked.thresholds,
        )
        with tempfile.TemporaryDirectory() as tmp:
            opts = ReportOptions(
                items=items,
                decimals=decimals,
                shows_every_reading=every,
                thresholds=th,
            )
            word = build_report(
                devices, load_report(), Path(tmp) / "a.docx", opts
            )
            doc = Document(str(word))
            self.assertIn(
                devices[0][0].name, "".join(doc.element.body.itertext())
            )
            rows = [[c.text for c in r.cells] for r in doc.tables[1].rows][1:]
            pdf = pypdf.PdfReader(
                str(
                    build_pdf(devices, load_report(), Path(tmp) / "a.pdf", opts)
                )
            )
            pdf_text = "\n".join(p.extract_text() for p in pdf.pages)
        machine = devices[0][0]
        self.assertIn(machine.name, html.unescape(page["html"]))
        self.assertEqual(
            rows,
            table_rows(devices[0][1], items, decimals, every, th(machine.no)),
        )
        self.assertEqual(
            [r for r in rows if any(r)], preview_rows(page["html"])
        )
        self.assertEqual(
            [
                len(pdf.pages),
                estimate,
                sum(
                    n
                    for _, n in estimate_report_pages(
                        devices,
                        load_report(),
                        options=ReportOptions(
                            items=items,
                            decimals=decimals,
                            thresholds=th,
                            shows_every_reading=every,
                        ),
                    )
                ),
            ],
            [page["total"]] * 3,
        )
        self.assertEqual(
            pdf_text.count("..."), sum(r[4] == "..." for r in rows)
        )
        return rows

    def seen(self, rows):
        point, out = "", []
        for r in rows:
            point = r[0] or point
            out.append((point[-2:], r[2], r[4], r[5]))
        return out

    def states(self, src):
        """What the tick list says of each value: 可选, or why it is grey."""
        return {
            v["label"]: v["reason"] or "可选"
            for g in src.measurement_catalog(DATABASE)
            for v in g["values"]
        }
