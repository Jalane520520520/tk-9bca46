"""Ticket 42: the checks of requirements 36 (Word or PDF saved under the path and name the Operator
chooses), 27 (the print button reaches the printer) and 32 (every page reads "数据来源：SPM Condmaster
Ruby"), through the web interface over the Client's recorded Database export (tests/real_export.py).

The native folder window cannot open in a test, so `output.FOLDER_PICKER` stands in for the window
the Operator answers. A real printer is ticket 45: here the check is that the print action hands
the app's printer interface (`print_file`) the PDF it made and the printer the Operator chose.
"""

import io
import json
import urllib.parse
from pathlib import Path
from unittest import mock

import docx
import pypdfium2 as pdfium

from spm_report import output, web
from tests.live_app import LiveApp
from tests.real_export import DATABASE, MACHINE

SOURCE_LINE = "数据来源：SPM Condmaster Ruby"
ALL_MACHINES = ["YM-7001", "YM-7001A", "PG-7006"]


class OutputChecks(LiveApp):
    def report_form(self, **changed):
        form = {
            "db": DATABASE,
            "machine": MACHINE,
            "item": "速度 RMS",
            "period": "latest",
        }
        form.update(changed)
        return form

    def pick_folder(self, folder: Path) -> str:
        """The Operator presses 选择… and picks `folder` in the folder window."""
        with mock.patch.object(
            output, "FOLDER_PICKER", lambda initial: (str(folder), "")
        ):
            got = self.req("POST", "/pickdir", {"dir": ""}, "op")
        self.assertEqual(got.status, 200)
        return json.loads(got.text)["dir"]

    def generate(self, **changed):
        got = self.req("POST", "/generate", self.report_form(**changed), "op")
        self.assertEqual(got.status, 200)
        self.assertIn("已生成", got.text)
        return got

    def test_word_and_pdf_land_in_the_chosen_folder_under_the_chosen_name(
        self,
    ):
        chosen = self.d / "现场报告"
        chosen.mkdir()
        picked = self.pick_folder(chosen)
        self.assertEqual(picked, str(chosen))
        for fmt, head in (("docx", b"PK"), ("pdf", b"%PDF-")):
            with self.subTest(fmt=fmt):
                page = self.generate(fmt=fmt, fname="三号机月报", outdir=picked)
                made = chosen / f"三号机月报.{fmt}"
                self.assertTrue(made.read_bytes().startswith(head))
                self.assertIn(made.name, page.text)
                link = self.download_link(page.text)
                self.assertEqual(
                    self.req("GET", link, who="op").body, made.read_bytes()
                )
        self.assertEqual(list((self.d / "out").iterdir()), [])

    def test_print_hands_the_made_pdf_to_the_chosen_printer(self):
        printed = []

        def printer_interface(path, printer):
            printed.append((Path(path).read_bytes()[:5], printer))
            return True, ""

        with (
            mock.patch.object(web.Handler, "print_after", True),
            mock.patch(
                "spm_report.web_post_report.print_file", printer_interface
            ),
        ):
            got = self.req(
                "POST",
                "/print",
                self.report_form(printer="办公室打印机"),
                "op",
            )
        self.assertEqual(got.status, 200)
        self.assertEqual(printed, [(b"%PDF-", "办公室打印机")])
        reply = json.loads(got.text)
        self.assertTrue(reply["ok"])
        self.assertIn("已打印", reply["text"])

    def test_a_printer_that_fails_is_said_and_the_report_is_not_lost(self):
        with (
            mock.patch.object(web.Handler, "print_after", True),
            mock.patch(
                "spm_report.web_post_report.print_file",
                lambda path, printer: (False, "打印未完成，请检查打印机"),
            ),
        ):
            got = self.req("POST", "/print", self.report_form(), "op")
        self.assertEqual(got.status, 200)
        reply = json.loads(got.text)
        self.assertFalse(reply["ok"])
        self.assertIn("没打印：打印未完成，请检查打印机", reply["text"])
        kept = self.req(
            "GET",
            "/download?f=" + urllib.parse.quote(reply["file"]),
            who="op",
        )
        self.assertTrue(kept.body.startswith(b"%PDF-"))

    def test_every_pdf_page_reads_the_data_source_line(self):
        page = self.generate(fmt="pdf", machine=ALL_MACHINES)
        body = self.req("GET", self.download_link(page.text), who="op").body
        pdf = pdfium.PdfDocument(body)
        self.assertGreater(len(pdf), 1)
        for i in range(len(pdf)):
            with self.subTest(page=i + 1):
                self.assertIn(
                    SOURCE_LINE, pdf[i].get_textpage().get_text_range()
                )

    def test_every_word_page_reads_the_data_source_line(self):
        page = self.generate(fmt="docx", machine=ALL_MACHINES)
        body = self.req("GET", self.download_link(page.text), who="op").body
        word = docx.Document(io.BytesIO(body))
        # Word shows a section's one header on every page only when no first-page or even-page
        # header replaces it there.
        self.assertFalse(word.settings.odd_and_even_pages_header_footer)
        for number, section in enumerate(word.sections):
            with self.subTest(section=number):
                self.assertFalse(section.different_first_page_header_footer)
                self.assertTrue(
                    any(
                        SOURCE_LINE in paragraph.text
                        for paragraph in section.header.paragraphs
                    )
                )
