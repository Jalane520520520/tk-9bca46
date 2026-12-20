import datetime
import tempfile
import unittest
from pathlib import Path

from docx import Document
from docx.oxml.ns import qn

from spm_report import page_plan as pp
from spm_report import render_layout
from spm_report import render_report as rr
from spm_report.config import ReportConfig
from spm_report.model import Machine
from tests.report_support import (
    WordPictureBox,
    WordSignOff,
    rd,
    runs,
    selection_of,
    table_texts,
)


def text_of(doc):
    return [p.text for p in doc.paragraphs]


class WordDocument(WordPictureBox, WordSignOff, unittest.TestCase):
    NOW = datetime.datetime(2026, 8, 11, 9, 5, 59)

    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())

    def build(self, devices, cfg=None, **kw):
        cfg = cfg or ReportConfig(picture_dir=self.dir / "pics", limits=[])
        drawing = {k: kw.pop(k) for k in ("title", "trial") if k in kw}
        if "thresholds" in kw:
            kw["alarm_values"] = kw.pop("thresholds")
        out = rr.build_report(
            selection_of(devices, **kw),
            cfg,
            self.dir / "out" / "r.docx",
            now=self.NOW,
            **drawing,
        )
        return Document(str(out)), out

    def one(self):
        return [
            (
                Machine("1", "YM-7001", "主齿轮箱"),
                [
                    rd("A-01", "HDm", 30.0, name="高速轴"),
                    rd("A-01", "HDc", 20.0),
                ],
            )
        ]

    def test_the_file_is_written_where_asked_even_when_the_folder_is_new(self):
        _, out = self.build(self.one())
        self.assertEqual(out, self.dir / "out" / "r.docx")
        self.assertTrue(out.exists())

    def test_a_folder_several_levels_deep_that_does_not_exist_yet_is_made(self):
        deep = self.dir / "新的" / "报告" / "r.docx"
        out = rr.build_report(
            selection_of(self.one()),
            ReportConfig(picture_dir=self.dir / "pics", limits=[]),
            deep,
            now=self.NOW,
        )
        self.assertEqual(out, deep)
        self.assertTrue(deep.exists())

    def test_the_page_is_a_4_with_the_margins_of_the_template_and_three_lines_top_left_on_every_page(
        self,
    ):
        doc, _ = self.build(self.one())
        sec = doc.sections[0]

        def cm(v):
            return round(v / 360000, 2)

        self.assertEqual(
            (cm(sec.page_width), cm(sec.page_height)), (21.0, 29.7)
        )
        self.assertEqual(
            (
                cm(sec.top_margin),
                cm(sec.bottom_margin),
                cm(sec.left_margin),
                cm(sec.right_margin),
            ),
            (2.3, 1.8, 1.8, 1.8),
        )
        self.assertEqual(
            (cm(sec.header_distance), cm(sec.footer_distance)), (0.8, 0.9)
        )
        header = sec.header.paragraphs
        self.assertEqual(
            [p.text for p in header][1:],
            ["打印时间：2026-08-11 09:05", "数据来源：SPM Condmaster Ruby"],
        )
        self.assertEqual(header[0].text, "第  页")
        self.assertIn('w:instr="PAGE"', header[0]._p.xml)
        self.assertEqual(len(header), 3)

    def test_the_three_header_lines_sit_tight_together_and_have_no_trial_mark_unless_asked(
        self,
    ):
        doc, _ = self.build(self.one())
        header = doc.sections[0].header.paragraphs
        self.assertEqual(
            [p.paragraph_format.space_after.pt for p in header], [0, 0, 0]
        )
        plain = Document()
        rr._page_header(plain.sections[0], self.NOW)
        self.assertEqual(
            plain.sections[0].header.paragraphs[2].text,
            "数据来源：SPM Condmaster Ruby",
        )

    def test_the_trial_mark_is_added_to_the_third_line_and_no_line_is_added(
        self,
    ):
        doc, _ = self.build(self.one(), trial=True)
        header = doc.sections[0].header.paragraphs
        self.assertEqual(len(header), 3)
        self.assertEqual(
            header[2].text, "数据来源：SPM Condmaster Ruby　（试用版）"
        )

    def test_a_document_without_a_given_time_uses_the_time_of_printing(self):
        before = datetime.datetime.now().replace(second=0, microsecond=0)
        doc = rr.new_document()
        stamp = doc.sections[0].header.paragraphs[1].text.split("：", 1)[1]
        self.assertGreaterEqual(
            datetime.datetime.strptime(stamp, "%Y-%m-%d %H:%M"), before
        )

    def test_the_body_text_is_simsun_10_5_without_extra_spacing(self):
        doc = rr.new_document(self.NOW)
        normal = doc.styles["Normal"]
        self.assertEqual(
            (normal.font.name, normal.font.size.pt), ("宋体", 10.5)
        )
        self.assertEqual(
            normal._element.rPr.rFonts.get(qn("w:eastAsia")), "宋体"
        )
        pf = normal.paragraph_format
        self.assertEqual(
            (pf.space_before.pt, pf.space_after.pt, pf.line_spacing),
            (0, 0, 1.0),
        )

    def test_each_device_starts_its_own_page_with_title_name_and_a_picture_box_with_the_limits(
        self,
    ):
        cfg = ReportConfig(
            title="一号线报告", picture_dir=self.dir / "pics", limits=[]
        )
        doc, _ = self.build(
            self.one() + [(Machine("2", "PG-7006", "熔融泵"), [])],
            cfg,
            thresholds={"HDm": {"预警": 5}},
        )
        titles = [p for p in doc.paragraphs if p.text == "一号线报告"]
        self.assertEqual(len(titles), 2)
        self.assertFalse(titles[0].paragraph_format.page_break_before)
        self.assertTrue(titles[1].paragraph_format.page_break_before)
        self.assertEqual(titles[0].alignment, 1)
        self.assertTrue(titles[0].runs[0].bold)
        self.assertEqual(titles[0].runs[0].font.size.pt, 18)
        names = [t for t in text_of(doc) if t.startswith("设备编号")]
        self.assertEqual(
            names,
            [
                "设备编号：YM-7001　　设备名称：主齿轮箱",
                "设备编号：PG-7006　　设备名称：熔融泵",
            ],
        )
        boxes = [t for t in doc.tables if len(t.columns) == 1]
        self.assertEqual(len(boxes), 2)
        self.assertEqual(
            [p.text for p in boxes[0].rows[0].cells[0].paragraphs],
            ["［测点图位置］", "HDm（HDn）：预警 5.00"],
        )

    def test_a_long_title_is_smaller_and_a_blank_title_keeps_a_blank_line(self):
        long = "甲" * 30
        doc, _ = self.build(
            self.one(), ReportConfig(title=long, picture_dir=self.dir / "pics")
        )
        run = [p for p in doc.paragraphs if p.text == long][0].runs[0]
        self.assertEqual(run.font.size.pt, render_layout.title_size(long))
        self.assertLess(run.font.size.pt, 18)
        doc, _ = self.build(self.one(), title="")
        blank = [p for p in doc.paragraphs if p.text == " "]
        self.assertEqual(len(blank), 1)
        self.assertEqual(blank[0].runs[0].font.size.pt, 18)
        doc, _ = self.build(self.one(), title="换个表头")
        self.assertIn("换个表头", text_of(doc))

    def test_the_value_table_has_the_six_columns_the_rows_and_a_line_under_the_header_only(
        self,
    ):
        doc, _ = self.build(self.one(), items=["HDm", "HDc"])
        table = [t for t in doc.tables if len(t.columns) == 6][0]
        self.assertEqual(
            table_texts(table),
            [
                list(pp.COLS),
                ["A-01", "高速轴", "HDm", "HDn", "30.00", "2026-08-11 14:35"],
                ["", "", "HDc", "HDn", "20.00", "2026-08-11 14:35"],
            ],
        )
        self.assertEqual(
            [round(c.width / 360000, 2) for c in table.columns],
            render_layout.WIDTHS,
        )
        self.assertEqual(
            [round(c.width / 360000, 2) for c in table.rows[1].cells],
            render_layout.WIDTHS,
        )
        xml = table._tbl.xml
        self.assertIn('<w:top w:val="nil"/>', xml)
        self.assertIn('<w:insideV w:val="nil"/>', xml)
        self.assertIn("<w:tblBorders>", xml)
        for side in ("left", "bottom", "right", "insideH"):
            self.assertIn(f'<w:{side} w:val="nil"/>', xml)
        self.assertIn('<w:tblLayout w:type="fixed"/>', xml)
        for cell in table.rows[0].cells:
            self.assertIn(
                '<w:bottom w:val="single" w:sz="8" w:color="000000"/>',
                cell._tc.xml,
            )
            self.assertTrue(runs(cell.paragraphs[0])[0].bold)
        self.assertNotIn("tcBorders", table.rows[1].cells[0]._tc.xml)

    def test_rows_have_an_exact_height_and_are_never_split_across_pages(self):
        doc, _ = self.build(self.one(), items=["HDm"])
        row = [t for t in doc.tables if len(t.columns) == 6][0].rows[1]
        xml = row._tr.xml
        self.assertIn('<w:trHeight w:val="270" w:hRule="exact"/>', xml)
        self.assertIn("<w:cantSplit/>", xml)

    def test_a_long_name_makes_its_row_higher(self):
        devices = [
            (Machine("1", "YM-7001", "x"), [rd("A", "HDm", 1, name="名" * 25)])
        ]
        doc, _ = self.build(devices, items=["HDm"])
        row = [t for t in doc.tables if len(t.columns) == 6][0].rows[1]
        self.assertIn('w:val="478" w:hRule="exact"', row._tr.xml)

    def test_a_table_of_more_than_thirty_rows_gets_tighter_and_smaller(self):
        many = [rd(f"P-{i:02d}", "HDm", 1.0) for i in range(31)]
        doc, _ = self.build(
            [(Machine("1", "YM-7001", "x"), many)], items=["HDm"]
        )
        row = [t for t in doc.tables if len(t.columns) == 6][0].rows[1]
        self.assertIn('w:val="225" w:hRule="exact"', row._tr.xml)
        self.assertEqual(runs(row.cells[0].paragraphs[0])[0].font.size.pt, 8.5)
        self.assertEqual(runs(row.cells[1].paragraphs[0])[0].font.size.pt, 7.5)
        few, _ = self.build(
            [(Machine("1", "YM-7001", "x"), many[:3])], items=["HDm"]
        )
        row = [t for t in few.tables if len(t.columns) == 6][0].rows[1]
        self.assertEqual(
            (
                runs(row.cells[0].paragraphs[0])[0].font.size.pt,
                runs(row.cells[1].paragraphs[0])[0].font.size.pt,
            ),
            (9, 8),
        )

    def test_exactly_thirty_rows_still_get_the_normal_height_and_size(self):
        thirty = [rd(f"P-{i:02d}", "HDm", 1.0) for i in range(30)]
        doc, _ = self.build(
            [(Machine("1", "YM-7001", "x"), thirty)], items=["HDm"]
        )
        row = [t for t in doc.tables if len(t.columns) == 6][0].rows[1]
        self.assertIn('w:val="270" w:hRule="exact"', row._tr.xml)
        self.assertEqual(runs(row.cells[0].paragraphs[0])[0].font.size.pt, 9)

    def test_a_flagged_value_gets_a_yellow_triangle_in_its_own_run(self):
        doc, _ = self.build(
            self.one(), items=["HDm"], thresholds={"HDm": {"预警": 5}}
        )
        table = [t for t in doc.tables if len(t.columns) == 6][0]
        cell = table.rows[1].cells[4]
        self.assertEqual(cell.text, "30.00 " + pp.WARN)
        value, triangle = runs(cell.paragraphs[0])
        self.assertEqual(value.text, "30.00")
        self.assertEqual(triangle.text, " " + pp.WARN)
        self.assertEqual(str(triangle.font.color.rgb), "F5A600")
        self.assertEqual(triangle.font.name, "Segoe UI Symbol")
        self.assertEqual(triangle.font.size.pt, 9)
        self.assertEqual(value.font.size.pt, 9)
        self.assertEqual([c.text for c in table.rows[-1].cells][-1], "故障")

    def test_a_device_without_results_says_so_in_one_merged_row(self):
        doc, _ = self.build([(Machine("1", "YM-7001", "x"), [])])
        table = [t for t in doc.tables if len(t.columns) == 6][0]
        self.assertEqual(len(table.rows), 2)
        self.assertEqual(
            {c.text for c in table.rows[1].cells}, {"（这台设备没有测量结果）"}
        )
        self.assertEqual(
            runs(table.rows[1].cells[0].paragraphs[0])[0].font.size.pt, 9.5
        )


if __name__ == "__main__":
    unittest.main()
