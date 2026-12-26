import datetime
import struct

from docx.oxml.ns import qn

from spm_report import page_plan as pp
from spm_report import render_report as rr
from spm_report.config import ReportConfig
from spm_report.measurement_catalog import DEFAULT_ITEMS, alarm_items, item
from spm_report.model import Machine, Reading
from spm_report.page_plan import Selection, plan_report

T1, T2, T3 = (
    datetime.datetime(2026, 8, 11, 14, 35),
    datetime.datetime(2026, 8, 12, 9, 5),
    datetime.datetime(2026, 8, 13, 7, 59),
)


def _unit(label):
    found = item(label)
    return found.unit if found else ""


def rd(point, tech, value, at=T1, unit=None, name=None):
    return Reading(
        point,
        name if name is not None else f"{point}名",
        tech,
        value,
        _unit(tech) if unit is None else unit,
        at,
    )


def runs(paragraph):
    return [r for r in paragraph.runs if r.text]


def table_texts(table):
    return [[c.text for c in r.cells] for r in table.rows]


class WordPictureBox:
    """Part of WordDocument (see there for setUp and build)."""

    def test_the_picture_box_says_where_the_picture_goes_or_that_it_cannot_be_read(
        self,
    ):
        pics = self.dir / "pics"
        pics.mkdir()
        (pics / "YM-7001.png").write_bytes(b"not a picture")
        doc, _ = self.build(self.one())
        box = [t for t in doc.tables if len(t.columns) == 1][0]
        self.assertEqual(
            box.rows[0].cells[0].paragraphs[0].text,
            "［测点图 YM-7001.png 无法读取，请重新上传］",
        )
        note = runs(box.rows[0].cells[0].paragraphs[0])[0]
        self.assertEqual(
            (note.font.size.pt, str(note.font.color.rgb)), (10, "999999")
        )
        pad = box.rows[0].cells[0].paragraphs[0].paragraph_format
        self.assertEqual(
            (round(pad.space_before.cm, 3), round(pad.space_after.cm, 3)),
            (round((5 - 0.463) / 2, 3),) * 2,
        )

    def test_the_empty_picture_box_is_one_bordered_cell_with_a_small_light_grey_note(
        self,
    ):
        doc, _ = self.build(self.one())
        box = [t for t in doc.tables if len(t.columns) == 1][0]
        self.assertEqual(len(box.rows), 1)
        self.assertEqual(box.style.name, "Table Grid")
        note = runs(box.rows[0].cells[0].paragraphs[0])[0]
        self.assertEqual(
            (note.text, note.font.size.pt, str(note.font.color.rgb)),
            ("［测点图位置］", 10, "999999"),
        )
        self.assertEqual(box.rows[0].cells[0].paragraphs[0].alignment, 1)
        sep = [
            p
            for p in doc.paragraphs
            if p.text == "" and p.paragraph_format.space_after is not None
        ]
        self.assertTrue(
            sep and all(p.paragraph_format.space_after.pt == 0 for p in sep)
        )

    def test_a_picture_exactly_as_high_as_the_box_is_not_shrunk(self):
        import zlib

        pics = self.dir / "pics"
        pics.mkdir()
        w, h = 16, 10
        raw = b"".join(b"\x00" + b"\xff\x00\x00" * w for _ in range(h))

        def chunk(kind, body):
            return (
                struct.pack(">I", len(body))
                + kind
                + body
                + struct.pack(">I", zlib.crc32(kind + body))
            )

        (pics / "YM-7001.png").write_bytes(
            b"\x89PNG\r\n\x1a\n"
            + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw))
            + chunk(b"IEND", b"")
        )
        doc, _ = self.build(self.one())
        shape = doc.inline_shapes[0]
        self.assertEqual(
            (shape.width, shape.height), (int(8 * 360000), int(5 * 360000))
        )

    def test_a_picture_is_placed_in_the_box_no_bigger_than_8_by_5_centimetres(
        self,
    ):
        import zlib

        pics = self.dir / "pics"
        pics.mkdir()

        def png(w, h):
            def chunk(kind, body):
                return (
                    struct.pack(">I", len(body))
                    + kind
                    + body
                    + struct.pack(">I", zlib.crc32(kind + body))
                )

            raw = b"".join(b"\x00" + b"\xff\x00\x00" * w for _ in range(h))
            return (
                b"\x89PNG\r\n\x1a\n"
                + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
                + chunk(b"IDAT", zlib.compress(raw))
                + chunk(b"IEND", b"")
            )

        (pics / "YM-7001.png").write_bytes(png(40, 10))
        (pics / "PG-7006.png").write_bytes(png(10, 40))
        devices = self.one() + [
            (Machine("2", "PG-7006", "y"), [rd("A", "HDm", 1)])
        ]
        doc, _ = self.build(devices)
        wide, tall = [t for t in doc.tables if len(t.columns) == 1]
        shapes = [
            t.rows[0].cells[0].paragraphs[0].runs[0].part.document.inline_shapes
            for t in (wide,)
        ]
        sizes = [(s.width / 360000, s.height / 360000) for s in shapes[0]]
        self.assertEqual(
            [(round(w, 2), round(h, 2)) for w, h in sizes],
            [(8.0, 2.0), (1.25, 5.0)],
        )
        wide_p = wide.rows[0].cells[0].paragraphs[0]
        self.assertEqual(round(wide_p.paragraph_format.space_before.cm, 2), 1.5)
        self.assertEqual(round(wide_p.paragraph_format.space_after.cm, 2), 1.5)
        tall_p = tall.rows[0].cells[0].paragraphs[0]
        self.assertEqual(round(tall_p.paragraph_format.space_before.cm, 2), 0.0)
        self.assertEqual(wide_p.alignment, 1)


class WordSignOff:
    """Part of WordDocument (see there for setUp and build)."""

    def test_the_sign_off_is_written_once_at_the_end_in_a_frame_stuck_to_the_bottom_margin(
        self,
    ):
        doc, _ = self.build(
            self.one() + [(Machine("2", "PG-7006", "y"), [rd("A", "HDm", 1)])]
        )
        end = [p for p in doc.paragraphs if p.text in rr.END_LINES]
        self.assertEqual([p.text for p in end], rr.END_LINES)
        for p in end:
            frame = p._p.pPr.find(qn("w:framePr"))
            self.assertEqual(
                frame.get(qn("w:w")), str(round(17.4 / 2.54 * 1440))
            )
            self.assertEqual(
                (
                    frame.get(qn("w:yAlign")),
                    frame.get(qn("w:vAnchor")),
                    frame.get(qn("w:hAnchor")),
                    frame.get(qn("w:wrap")),
                    frame.get(qn("w:xAlign")),
                    frame.get(qn("w:hSpace")),
                ),
                ("bottom", "margin", "margin", "notBeside", "left", "0"),
            )
            self.assertEqual(p.runs[0].font.size.pt, 10.5)
            self.assertEqual(
                p.runs[0]._r.rPr.rFonts.get(qn("w:eastAsia")), "宋体"
            )
            self.assertEqual(p._p.pPr[0].tag, qn("w:framePr"))
            self.assertIsNone(p._p.pPr.find(qn("w:pageBreakBefore")))
        self.assertEqual(
            [p.paragraph_format.space_after.pt for p in end], [8, 8, 0]
        )

    def test_when_the_last_table_leaves_no_room_the_sign_off_moves_to_a_page_of_its_own(
        self,
    ):
        rows = [rd(f"P-{i:02d}", "HDm", 1.0) for i in range(44)]
        doc, _ = self.build(
            [(Machine("1", "YM-7001", "x"), rows)], items=["HDm"]
        )
        end = [p for p in doc.paragraphs if p.text in rr.END_LINES]
        self.assertIsNotNone(end[0]._p.pPr.find(qn("w:pageBreakBefore")))
        self.assertIsNone(end[1]._p.pPr.find(qn("w:pageBreakBefore")))
        pPr = end[0]._p.pPr
        self.assertEqual(
            [c.tag for c in pPr][:2], [qn("w:pageBreakBefore"), qn("w:framePr")]
        )  # Word wants this order
        few, _ = self.build(
            [(Machine("1", "YM-7001", "x"), rows[:3])], items=["HDm"]
        )
        self.assertIsNone(
            [p for p in few.paragraphs if p.text in rr.END_LINES][
                0
            ]._p.pPr.find(qn("w:pageBreakBefore"))
        )

    def test_the_room_the_limit_text_takes_counts_when_deciding_about_that_page(
        self,
    ):
        rows = [rd(f"P-{i:02d}", "HDm", 1.0) for i in range(33)]
        doc, _ = self.build(
            [(Machine("1", "YM-7001", "x"), rows)], items=["HDm"]
        )
        end = [p for p in doc.paragraphs if p.text in rr.END_LINES]
        self.assertIsNone(end[0]._p.pPr.find(qn("w:pageBreakBefore")))
        th = {
            label: {"正常": 1, "预警": 2, "停机": 3}
            for label in (i.label for i in alarm_items())
        }
        doc, _ = self.build(
            [(Machine("1", "YM-7001", "x"), rows)], items=["HDm"], thresholds=th
        )
        end = [p for p in doc.paragraphs if p.text in rr.END_LINES]
        self.assertIsNotNone(end[0]._p.pPr.find(qn("w:pageBreakBefore")))

    def test_a_report_of_no_devices_still_has_its_sign_off(self):
        doc, _ = self.build([])
        self.assertEqual(
            [p.text for p in doc.paragraphs if p.text in rr.END_LINES],
            rr.END_LINES,
        )
        self.assertIsNone(
            [p for p in doc.paragraphs if p.text in rr.END_LINES][
                0
            ]._p.pPr.find(qn("w:pageBreakBefore"))
        )

    def test_limits_of_one_device_do_not_leak_to_the_next(self):
        def th(no):
            return {"HDm": {"预警": 5}} if no == "YM-7001" else {}

        devices = self.one() + [
            (Machine("2", "PG-7006", "y"), [rd("A", "HDm", 99.0)])
        ]
        doc, _ = self.build(devices, items=["HDm"], thresholds=th)
        first, second = [t for t in doc.tables if len(t.columns) == 1]
        self.assertEqual(
            [p.text for p in first.rows[0].cells[0].paragraphs][1:],
            ["HDm（HDn）：预警 5.00"],
        )
        self.assertEqual(
            [p.text for p in second.rows[0].cells[0].paragraphs][1:], []
        )
        values = [t for t in doc.tables if len(t.columns) == 6]
        self.assertTrue(values[0].rows[1].cells[4].text.endswith(pp.WARN))
        self.assertEqual(values[1].rows[1].cells[4].text, "99.00")

    def test_the_limits_in_the_config_are_used_when_none_were_typed(self):
        cfg = ReportConfig(
            picture_dir=self.dir / "pics",
            limits=["速度 RMS（mm/sec）：停机 7.2"],
        )
        doc, _ = self.build(self.one(), cfg)
        box = [t for t in doc.tables if len(t.columns) == 1][0]
        self.assertEqual(
            [p.text for p in box.rows[0].cells[0].paragraphs][1:],
            ["速度 RMS（mm/sec）：停机 7.2"],
        )
        self.assertEqual(
            runs(box.rows[0].cells[0].paragraphs[1])[0].font.size.pt, 11
        )

    def test_whole_numbers_apply_to_values_and_limits_keep_two_decimals(self):
        doc, _ = self.build(
            self.one(),
            items=["HDm"],
            decimals=0,
            thresholds={"HDm": {"预警": 7.6}},
        )
        box = [t for t in doc.tables if len(t.columns) == 1][0]
        self.assertEqual(
            box.rows[0].cells[0].paragraphs[1].text,
            "HDm（HDn）：预警 7.60",  # Jalane 12-18, was 11-26
        )
        table = [t for t in doc.tables if len(t.columns) == 6][0]
        self.assertEqual(table.rows[1].cells[4].text, "30 " + pp.WARN)

    def test_every_measurement_is_listed_when_asked(self):
        series = [rd("A", "HDm", 1, T1), rd("A", "HDm", 2, T2)]
        doc, _ = self.build(
            [(Machine("1", "YM-7001", "x"), series)],
            items=["HDm"],
            shows_every_reading=True,
        )
        table = [t for t in doc.tables if len(t.columns) == 6][0]
        self.assertEqual(
            [r[4] for r in table_texts(table)[1:]], ["2.00", "1.00"]
        )


def plan_pages(
    machines,
    cfg,
    items=DEFAULT_ITEMS,
    decimals=2,
    alarm_values=None,
    shows_every_reading=False,
):
    """(Machine number, pages) for each Machine, as the Report page plan sets them."""
    sel = Selection(
        machines, items, decimals, shows_every_reading, alarm_values
    )
    return [(p.machine.no, p.page_count) for p in plan_report(sel, cfg)]


def selection_of(
    machines,
    items=DEFAULT_ITEMS,
    decimals=2,
    alarm_values=None,
    shows_every_reading=False,
):
    """A Report's Selection with the defaults the page uses, for tests that draw one."""
    return Selection(
        machines, items, decimals, shows_every_reading, alarm_values
    )
