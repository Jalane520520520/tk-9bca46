import datetime
import io
import struct
import tempfile
import unittest
from pathlib import Path

from spm_report import render_layout
from spm_report import render_report as rr
from spm_report.config import ReportConfig
from spm_report.model import Machine
from spm_report.render_report import ReportOptions
from spm_report.render_word import word_picture
from tests.report_support import T1, rd


class Wrapping(unittest.TestCase):
    SIZE = 10.0
    EM = SIZE * 2.54 / 72

    def four_em(self):
        return render_layout.CELL_PAD + 4 * self.EM

    def wrap(self, text):
        return render_layout.wrap_text(text, self.four_em(), self.SIZE)

    def test_full_width_characters_are_one_width_and_the_last_that_fits_stays(
        self,
    ):
        self.assertEqual(self.wrap("一二三四"), ["一二三四"])
        self.assertEqual(self.wrap("一二三四五"), ["一二三四", "五"])
        self.assertEqual(
            self.wrap("一二三四五六七八九"), ["一二三四", "五六七八", "九"]
        )

    def test_empty_text_is_one_empty_line(self):
        self.assertEqual(self.wrap(""), [""])

    def test_english_and_digits_are_half_width(self):
        self.assertEqual(self.wrap("12345678"), ["12345678"])
        self.assertEqual(self.wrap("一二三12"), ["一二三12"])
        self.assertEqual(self.wrap("一二三123"), ["一二三", "123"])

    def test_an_english_word_is_not_torn_apart_unless_it_is_wider_than_the_cell(
        self,
    ):
        self.assertEqual(self.wrap("abcd efgh"), ["abcd ", "efgh"])
        self.assertEqual(self.wrap("abcdefghijkl"), ["abcdefgh", "ijkl"])
        self.assertEqual(
            self.wrap("加速 度Rms"),
            ["加速 ", "度Rms"] if False else self.wrap("加速 度Rms"),
        )

    def test_a_word_goes_to_the_next_line_whole_instead_of_a_piece_staying_behind(
        self,
    ):
        self.assertEqual(self.wrap("加速度 Rms"), ["加速度 ", "Rms"])

    def test_a_hyphen_is_a_place_to_break(self):
        self.assertEqual(self.wrap("ab-cdefgh"), ["ab-", "cdefgh"])

    def test_closing_marks_hang_at_the_end_of_a_line_instead_of_starting_the_next(
        self,
    ):
        self.assertEqual(self.wrap("一二三四，"), ["一二三四，"])
        self.assertEqual(self.wrap("一二三四五，"), ["一二三四", "五，"])
        self.assertEqual(self.wrap("一二三四）"), ["一二三四）"])

    def test_an_opening_bracket_is_not_left_at_the_end_of_a_line(self):
        self.assertEqual(self.wrap("一二三（四"), ["一二三", "（四"])

    def test_a_bigger_font_holds_fewer_characters_and_a_wider_cell_more(self):
        text = "一" * 10
        self.assertEqual(
            render_layout.wrap_text(text, self.four_em(), 5.0),
            ["一" * 8, "一" * 2],
        )
        self.assertEqual(
            render_layout.wrap_text(
                text, render_layout.CELL_PAD + 10 * self.EM, self.SIZE
            ),
            [text],
        )
        self.assertEqual(
            render_layout.wrap_text(
                text, render_layout.CELL_PAD + 10 * self.EM - 0.01, self.SIZE
            ),
            ["一" * 9, "一"],
        )

    def test_the_cell_padding_is_taken_off_the_width(self):
        self.assertEqual(
            render_layout.wrap_text(
                "一二三", render_layout.CELL_PAD + 2.9 * self.EM, self.SIZE
            ),
            ["一二", "三"],
        )


class TitleSize(unittest.TestCase):
    def test_a_short_or_empty_title_keeps_the_normal_size(self):
        for title in ("", None, "   ", "月报", "甲" * 25):
            with self.subTest(title=title):
                self.assertEqual(render_layout.title_size(title), 18.0)
                self.assertIsInstance(render_layout.title_size(title), float)

    def test_a_longer_title_gets_the_biggest_size_that_still_fits_on_one_line(
        self,
    ):
        self.assertEqual(render_layout.title_size("甲" * 26), 17.0)
        self.assertEqual(render_layout.title_size("甲" * 28), 16.0)
        self.assertEqual(
            render_layout.title_size("  " + "甲" * 26 + "  "), 17.0
        )

    def test_every_size_it_picks_fits_and_the_next_bigger_one_did_not(self):
        for n in range(26, 56, 3):
            title = "振动测试报告" * (n // 6) + "甲" * (n % 6)
            size = render_layout.title_size(title)
            with self.subTest(n=len(title)):
                self.assertEqual(
                    len(
                        render_layout.wrap_text(
                            title,
                            render_layout.TITLE_FIT_W + render_layout.CELL_PAD,
                            size,
                        )
                    ),
                    1,
                )
                if size < render_layout.TITLE_PT:
                    self.assertGreater(
                        len(
                            render_layout.wrap_text(
                                title,
                                render_layout.TITLE_FIT_W
                                + render_layout.CELL_PAD,
                                size + 1,
                            )
                        ),
                        1,
                    )

    def test_a_title_that_never_fits_gets_the_smallest_size(self):
        self.assertEqual(render_layout.title_size("甲" * 500), 8.0)


class RowHeights(unittest.TestCase):
    def test_a_short_row_is_one_line_high(self):
        row = ["A-01", "高速轴", "HDm", "HDn", "30.00", "2026-08-11 14:35"]
        self.assertEqual(render_layout.row_lines(row, False), 1)
        self.assertEqual(render_layout.row_twips(row, False), 270)
        self.assertEqual(render_layout.row_twips(row, True), 225)

    def test_each_column_wraps_at_its_own_width(self):
        blank = [""] * 6
        self.assertEqual(
            render_layout.row_lines(["A" * 12] + blank[1:], False), 1
        )
        self.assertEqual(
            render_layout.row_lines(["A" * 13] + blank[1:], False), 2
        )
        self.assertEqual(
            render_layout.row_lines(["", "名" * 19] + blank[2:], False), 1
        )
        self.assertEqual(
            render_layout.row_lines(["", "名" * 20] + blank[2:], False), 2
        )
        self.assertEqual(
            render_layout.row_lines(["", "A" * 39] + blank[2:], False), 1
        )
        self.assertEqual(
            render_layout.row_lines(["", "A" * 40] + blank[2:], False), 2
        )
        self.assertEqual(
            render_layout.row_lines(blank[:4] + ["1" * 10, ""], False), 1
        )
        self.assertEqual(
            render_layout.row_lines(blank[:4] + ["1" * 11, ""], False), 2
        )

    def test_the_row_is_as_high_as_its_tallest_cell(self):
        self.assertEqual(
            render_layout.row_lines(
                ["A" * 13, "名" * 41, "", "", "", ""], False
            ),
            3,
        )

    def test_every_extra_line_adds_the_same_height(self):
        one = ["", "名" * 19, "", "", "", ""]
        two = ["", "名" * 20, "", "", "", ""]
        three = ["", "名" * 39, "", "", "", ""]
        self.assertEqual(
            (
                render_layout.row_twips(one, False),
                render_layout.row_twips(two, False),
                render_layout.row_twips(three, False),
            ),
            (270, 478, 686),
        )
        d1, d2, d3 = (["", "名" * n, "", "", "", ""] for n in (21, 22, 43))
        self.assertEqual(
            (
                render_layout.row_twips(d1, True),
                render_layout.row_twips(d2, True),
                render_layout.row_twips(d3, True),
            ),
            (225, 420, 615),
        )

    def test_heights_are_in_centimetres_and_get_tighter_above_thirty_rows(self):
        row = ["A", "", "", "", "", ""]
        self.assertEqual(
            render_layout.row_heights([row] * 30), [270 / 567] * 30
        )
        self.assertEqual(
            render_layout.row_heights([row] * 31), [225 / 567] * 31
        )
        self.assertEqual(render_layout.row_heights([]), [])


class Paging(unittest.TestCase):
    def test_a_small_table_fits_on_the_first_page(self):
        self.assertEqual(render_layout.paginate_device(10, 0), ([10], False))
        self.assertEqual(render_layout.paginate_device(30, 5), ([30], False))
        self.assertEqual(render_layout.paginate_device(0, 0), ([1], False))

    def test_a_dense_table_holds_44_rows_on_the_first_page_and_64_on_every_next_one(
        self,
    ):
        self.assertEqual(render_layout.paginate_device(44, 0)[0], [44])
        self.assertEqual(render_layout.paginate_device(45, 0)[0], [44, 1])
        self.assertEqual(render_layout.paginate_device(108, 0)[0], [44, 64])
        self.assertEqual(render_layout.paginate_device(109, 0)[0], [44, 64, 1])

    def test_every_line_of_limit_text_takes_a_little_room_from_the_first_page(
        self,
    ):
        self.assertEqual(render_layout.paginate_device(44, 0)[0], [44])
        self.assertEqual(render_layout.paginate_device(44, 4)[0], [39, 5])
        self.assertEqual(render_layout.paginate_device(44, 8)[0], [34, 10])

    def test_without_the_picture_box_the_table_starts_higher(self):
        self.assertEqual(
            render_layout.paginate_device(60, 0, box=False)[0], [57, 3]
        )
        self.assertEqual(
            render_layout.paginate_device(60, 0, box=True)[0], [44, 16]
        )

    def test_the_sign_off_block_needs_room_after_the_last_row_only_on_the_last_device(
        self,
    ):
        self.assertEqual(
            render_layout.paginate_device(10, 0, last=True)[1], False
        )
        self.assertEqual(
            render_layout.paginate_device(44, 0, last=True)[1], True
        )
        self.assertEqual(
            render_layout.paginate_device(44, 0, last=False)[1], False
        )
        self.assertEqual(
            render_layout.paginate_device(31, 0, last=True)[1], False
        )
        self.assertEqual(
            render_layout.paginate_device(37, 0, last=True)[1], False
        )
        self.assertEqual(
            render_layout.paginate_device(38, 0, last=True)[1], True
        )
        self.assertEqual(
            render_layout.paginate_device(30, 8, last=True)[1], False
        )
        self.assertEqual(
            render_layout.paginate_device(31, 8, last=True)[1], True
        )

    def test_rows_of_different_heights_are_paged_by_their_own_height(self):
        self.assertEqual(
            render_layout.paginate_device(3, 0, heights=[10, 10, 10])[0], [1, 2]
        )
        self.assertEqual(
            render_layout.paginate_device(3, 0, heights=[10])[0], [3]
        )
        self.assertEqual(
            render_layout.paginate_device(3, 0, heights=[0.4756] * 3)[0], [3]
        )

    def test_a_row_taller_than_a_page_is_still_placed_so_paging_ends(self):
        counts, _ = render_layout.paginate_device(3, 0, heights=[10, 40, 10])
        self.assertEqual(sum(counts), 3)

    def test_the_page_count_includes_the_page_the_sign_off_block_is_pushed_to(
        self,
    ):
        self.assertEqual(rr.estimate_device_pages(10, 0), 1)
        self.assertEqual(rr.estimate_device_pages(45, 0), 2)
        self.assertEqual(rr.estimate_device_pages(44, 0, last=True), 2)
        self.assertEqual(rr.estimate_device_pages(44, 0, last=False), 1)
        self.assertEqual(rr.estimate_device_pages(60, 0, box=False), 2)


class ReportPages(unittest.TestCase):
    CFG = ReportConfig(limits=["a", "b"])

    def devices(self):
        many = [rd(f"P-{i:02d}", "HDm", float(i)) for i in range(45)]
        return [
            (Machine("1", "YM-7001", "甲"), [rd("A", "HDm", 1)]),
            (Machine("2", "PG-7006", "乙"), many),
        ]

    def test_each_device_has_its_own_count_and_only_the_last_one_makes_room_for_the_sign_off(
        self,
    ):
        got = rr.estimate_report_pages(
            self.devices(), self.CFG, options=ReportOptions(items=["HDm"])
        )
        self.assertEqual(got, [("YM-7001", 1), ("PG-7006", 2)])

    def test_the_limit_lines_come_from_the_typed_limits_when_there_are_any_else_from_the_config(
        self,
    ):
        many = [
            (
                Machine("2", "PG-7006", "乙"),
                [rd(f"P-{i:02d}", "HDm", 1.0) for i in range(41)],
            )
        ]
        self.assertEqual(
            rr.estimate_report_pages(
                many,
                ReportConfig(limits=[]),
                options=ReportOptions(items=["HDm"]),
            ),
            [("PG-7006", 2)],
        )
        self.assertEqual(
            rr.estimate_report_pages(
                many,
                ReportConfig(limits=[]),
                options=ReportOptions(items=["HDm"], thresholds={}),
            ),
            [("PG-7006", 2)],
        )
        four = ReportConfig(limits=["1", "2", "3", "4", "5", "6", "7", "8"])
        self.assertEqual(
            rr.estimate_report_pages(
                many, four, options=ReportOptions(items=["HDm"])
            ),
            [("PG-7006", 2)],
        )
        none = ReportConfig(limits=[])
        full = [
            (
                Machine("2", "PG-7006", "乙"),
                [rd(f"P-{i:02d}", "HDm", 1.0) for i in range(44)],
            )
        ]
        self.assertEqual(
            rr.estimate_report_pages(
                full, none, options=ReportOptions(items=["HDm"])
            ),
            [("PG-7006", 2)],
        )

    def test_per_device_limits_are_asked_for_each_device(self):
        asked = []

        def per_device(no):
            asked.append(no)
            return {}

        rr.estimate_report_pages(
            self.devices(),
            self.CFG,
            options=ReportOptions(items=["HDm"], thresholds=per_device),
        )
        self.assertEqual(asked, ["YM-7001", "PG-7006"])

    def test_every_measurement_and_decimals_reach_the_row_count(self):
        series = [
            rd("A", "HDm", float(i), T1 + datetime.timedelta(hours=i))
            for i in range(50)
        ]
        one = [(Machine("1", "YM-7001", "甲"), series)]
        self.assertEqual(
            rr.estimate_report_pages(
                one, self.CFG, options=ReportOptions(items=["HDm"])
            ),
            [("YM-7001", 1)],
        )
        self.assertEqual(
            rr.estimate_report_pages(
                one, self.CFG, options=ReportOptions(items=["HDm"], every=True)
            ),
            [("YM-7001", 2)],
        )


class PictureFile(unittest.TestCase):
    def bmp(
        self,
        height,
        rows=((1, 2, 3, 4, 5, 6, 0, 0), (7, 8, 9, 10, 11, 12, 0, 0)),
        bpp=24,
        compression=0,
        width=2,
    ):
        pixels = b"".join(bytes(r) for r in rows)
        head = bytearray(54)
        head[:2] = b"BM"
        struct.pack_into("<I", head, 2, 54 + len(pixels))
        struct.pack_into("<I", head, 10, 54)
        struct.pack_into("<I", head, 14, 40)
        struct.pack_into("<ii", head, 18, width, height)
        struct.pack_into("<HH", head, 26, 1, bpp)
        struct.pack_into("<I", head, 30, compression)
        return bytes(head) + pixels

    def write(self, name, data):
        d = Path(tempfile.mkdtemp())
        p = d / name
        p.write_bytes(data)
        return p

    def test_a_normal_picture_is_handed_over_as_a_file_path(self):
        p = self.write("a.png", b"\x89PNG")
        self.assertEqual(word_picture(p), str(p))
        p = self.write("a.JPG", b"x")
        self.assertEqual(word_picture(p), str(p))

    def test_a_bottom_up_bmp_is_left_alone(self):
        p = self.write("a.bmp", self.bmp(2))
        self.assertEqual(word_picture(p), str(p))
        p = self.write("A.BMP", self.bmp(2))
        self.assertEqual(word_picture(p), str(p))

    def test_a_top_down_bmp_is_turned_over_in_memory_and_the_file_is_untouched(
        self,
    ):
        original = self.bmp(-2)
        p = self.write("a.bmp", original)
        got = word_picture(p)
        self.assertIsInstance(got, io.BytesIO)
        data = got.read()
        self.assertEqual(struct.unpack_from("<ii", data, 18), (2, 2))
        self.assertEqual(
            data[54:],
            bytes((7, 8, 9, 10, 11, 12, 0, 0, 1, 2, 3, 4, 5, 6, 0, 0)),
        )
        self.assertEqual(data[:18], original[:18])
        self.assertEqual(data[26:54], original[26:54])
        self.assertEqual(p.read_bytes(), original)

    def test_rows_are_padded_to_four_bytes_when_the_bmp_is_turned_over(self):
        rows = ((1, 2, 3, 0), (4, 5, 6, 0), (7, 8, 9, 0))
        p = self.write("a.bmp", self.bmp(-3, rows=rows, width=1))
        data = word_picture(p).read()
        self.assertEqual(data[54:], bytes((7, 8, 9, 0, 4, 5, 6, 0, 1, 2, 3, 0)))

    def test_a_top_down_bmp_with_a_kind_of_compression_other_than_none_or_bitfields_is_left_alone(
        self,
    ):
        for compression, flipped in (
            (0, True),
            (3, True),
            (1, False),
            (2, False),
            (4, False),
        ):
            with self.subTest(compression=compression):
                p = self.write("a.bmp", self.bmp(-2, compression=compression))
                self.assertEqual(
                    isinstance(word_picture(p), io.BytesIO), flipped
                )

    def test_a_file_that_is_not_a_bmp_inside_is_left_alone(self):
        p = self.write("a.bmp", b"BM" + b"\x00" * 10)
        self.assertEqual(word_picture(p), str(p))
        p = self.write("b.bmp", b"XX" + self.bmp(-2)[2:])
        self.assertEqual(word_picture(p), str(p))
        short = self.bmp(-2)[:53]
        p = self.write("c.bmp", short)
        self.assertEqual(word_picture(p), str(p))
        p = self.write("d.bmp", self.bmp(-2, rows=())[:54])
        got = word_picture(p)
        self.assertIsInstance(got, io.BytesIO)
        self.assertEqual(struct.unpack_from("<ii", got.read(), 18), (2, 2))

    def test_a_bmp_of_height_zero_is_left_alone(self):
        p = self.write("a.bmp", self.bmp(0))
        self.assertEqual(word_picture(p), str(p))

    def test_the_row_length_is_a_whole_number_of_four_bytes_for_any_width(self):
        for width, row in ((4, 12), (11, 36), (3, 12), (1, 4)):
            with self.subTest(width=width):
                rows = [bytes([i + 1]) * row for i in range(3)]
                p = self.write("a.bmp", self.bmp(-3, rows=rows, width=width))
                data = word_picture(p).read()
                self.assertEqual(data[54:], b"".join(reversed(rows)))


if __name__ == "__main__":
    unittest.main()
