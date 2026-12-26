"""The PDF and the preview draw page one from one set of numbers (standards H8,
ticket 17, App 2). Each case goes through what the Operator uses: the preview
(`web.preview_data`) and the Generate button (`web.make_report`), on the Client's
real export (tests/real_export.py)."""

import dataclasses
import re
import unittest
from unittest import mock

import pypdfium2 as pdfium
import pypdfium2.raw as pdfium_c

from spm_report import page_plan, render_layout
from spm_report.model import Machine
from tests.real_export import MACHINE
from tests.test_renderer_parity import (
    CM,
    LONG_MACHINE,
    LONG_TITLE,
    SHORT_TITLE,
    Parity,
    form,
    machine_with,
)

PAGE_H = 29.7 * CM


def frame_bottom_cm(pdf_path):
    """The bottom of the picture frame (the one rectangle 17.4 cm wide), in cm from
    the paper's top."""
    page = pdfium.PdfDocument(str(pdf_path))[0]
    for obj in page.get_objects(filter=[pdfium_c.FPDF_PAGEOBJ_PATH]):
        left, bottom, right, _ = obj.get_bounds()
        if abs((right - left) - 17.4 * CM) < 1:
            return (PAGE_H - bottom) / CM
    raise AssertionError("no picture frame on page one")


def preview_box_height(preview):
    return float(
        re.search(r"class=box style='height:([\d.]+)cm", preview["html"]).group(
            1
        )
    )


def preview_limit_tops(preview):
    return [
        float(t)
        for t in re.findall(r"class=lim style='top:([\d.]+)cm", preview["html"])
    ]


ONE, TWO, THREE = (
    "{}",
    '{"HDm": {"正常": 1}}',
    '{"HDm": {"正常": 1}, "HDc": {"预警": 2}}',
)


class PageOneGeometry(Parity):
    def test_the_frame_and_the_limit_lines_are_where_page_one_says(self):
        for limits, lines in ((ONE, 0), (TWO, 1), (THREE, 2)):
            with self.subTest(limit_lines=lines):
                preview, pdf = self.report(
                    machine_with(2), form(SHORT_TITLE, limits=limits)
                )
                tops = preview_limit_tops(preview)
                self.assertEqual(len(tops), lines)
                geometry = render_layout.page_one(
                    SHORT_TITLE,
                    Machine("1", MACHINE, "x"),
                    render_layout.PageShape(lines, False),
                )
                self.assertEqual(
                    preview_box_height(preview), round(geometry.box_h, 3)
                )
                self.assertEqual(
                    tops, [round(v, 3) for v in geometry.limit_offsets]
                )
                self.assertAlmostEqual(
                    frame_bottom_cm(pdf),
                    render_layout.BOX_TOP + geometry.box_h,
                    places=1,
                )

    def test_changing_page_one_moves_the_pdf_and_the_preview_together(self):
        real = render_layout.page_one

        def taller(*args, **kw):
            return dataclasses.replace(
                real(*args, **kw), box_h=real(*args, **kw).box_h + 2
            )

        f = form(SHORT_TITLE, limits=TWO)
        src = machine_with(2)
        before_preview, before_pdf = self.report(src, f)
        with mock.patch.object(page_plan, "page_one", taller):
            after_preview, after_pdf = self.report(src, f)
        self.assertAlmostEqual(
            preview_box_height(after_preview)
            - preview_box_height(before_preview),
            2,
            places=2,
        )
        self.assertAlmostEqual(
            frame_bottom_cm(after_pdf) - frame_bottom_cm(before_pdf),
            2,
            places=1,
        )

    def test_a_long_title_and_machine_name_read_the_same_in_both(self):
        src = machine_with(2, machine_name=LONG_MACHINE)
        preview, pdf = self.report(src, form(LONG_TITLE))
        geometry = render_layout.page_one(
            LONG_TITLE,
            Machine("1", MACHINE, LONG_MACHINE),
            render_layout.PageShape(0, False),
        )
        self.assertLess(geometry.title_size, render_layout.TITLE_PT)
        self.assertLess(geometry.info_size, render_layout.INFO_PT)
        for line in geometry.title_lines + geometry.info_lines:
            self.assertIn(line.replace("&", "&amp;"), preview["html"])
        text = pdfium.PdfDocument(str(pdf))[0].get_textpage().get_text_range()
        for line in geometry.title_lines + geometry.info_lines:
            self.assertIn(line, text)


if __name__ == "__main__":
    unittest.main()
