import base64
import datetime
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from spm_report import output
from tests.output_support import Completed


class CleanName(unittest.TestCase):
    def test_characters_windows_does_not_allow_are_dropped(self):
        for bad in '\\/:*?"<>|':
            with self.subTest(char=bad):
                self.assertEqual(output.clean_name(f"a{bad}b"), "ab")
        self.assertEqual(output.clean_name("a\x00b\x1fc\x0ad"), "abcd")
        self.assertEqual(output.clean_name("一号 线\x1f报告"), "一号 线报告")

    def test_the_extension_the_user_typed_is_not_doubled(self):
        for typed, want in (
            ("月报.docx", "月报"),
            ("月报.DOC", "月报"),
            ("月报.pdf", "月报"),
            ("月报.PdF", "月报"),
            ("月报.txt", "月报.txt"),
            ("月报.docx.pdf", "月报.docx"),
            ("月报.pdf.docx", "月报.pdf"),
            ("pdf", "pdf"),
            ("docx", "docx"),
            ("a.pdfx", "a.pdfx"),
            ("a.pdf.bak", "a.pdf.bak"),
        ):
            with self.subTest(typed=typed):
                self.assertEqual(output.clean_name(typed), want)

    def test_spaces_and_dots_around_the_name_are_trimmed(self):
        self.assertEqual(output.clean_name("  月报  "), "月报")
        self.assertEqual(output.clean_name(" . 月报 . "), "月报")
        self.assertEqual(output.clean_name("..月报.."), "月报")
        self.assertEqual(output.clean_name("月报 .docx"), "月报")
        self.assertEqual(output.clean_name("月报. .pdf"), "月报")

    def test_letters_at_the_ends_of_the_name_are_not_trimmed_with_the_spaces_and_dots(
        self,
    ):
        for typed, want in (
            ("MAX", "MAX"),
            ("Xray X", "Xray X"),
            ("X.月报.X", "X.月报.X"),
            ("月报X. ", "月报X"),
        ):
            with self.subTest(typed=typed):
                self.assertEqual(output.clean_name(typed), want)

    def test_empty_means_use_the_default_name(self):
        for empty in (None, "", "   ", ".", ".docx", "?*", " . "):
            with self.subTest(empty=empty):
                self.assertEqual(output.clean_name(empty), "")

    def test_at_most_eighty_characters(self):
        self.assertEqual(output.clean_name("甲" * 80), "甲" * 80)
        self.assertEqual(output.clean_name("甲" * 81), "甲" * 80)
        self.assertEqual(output.clean_name("甲" * 200 + ".docx"), "甲" * 80)
        self.assertEqual(output.clean_name("a/" * 100), "a" * 80)


class OutFolder(unittest.TestCase):
    def test_empty_means_the_default_report_folder(self):
        default = Path("/some/default")
        for empty in (None, "", "   "):
            with self.subTest(empty=empty):
                self.assertEqual(
                    output.out_folder(empty, default), (default, "")
                )

    def test_an_existing_absolute_folder_is_used_as_typed(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(output.out_folder(d, Path("/x")), (Path(d), ""))
            self.assertEqual(
                output.out_folder(f"  {d}  ", Path("/x")), (Path(d), "")
            )

    def test_a_missing_folder_is_an_error_and_never_swapped_for_another_one(
        self,
    ):
        with tempfile.TemporaryDirectory() as d:
            gone = str(Path(d) / "不存在")
            self.assertEqual(
                output.out_folder(f" {gone} ", Path("/x")),
                (None, f"保存位置「{gone}」不存在，请重新选择文件夹"),
            )
            a_file = Path(d) / "报告.docx"
            a_file.write_bytes(b"x")
            self.assertEqual(
                output.out_folder(str(a_file), Path("/x")),
                (None, f"保存位置「{a_file}」不存在，请重新选择文件夹"),
            )

    def test_a_relative_path_is_not_accepted_even_when_it_exists(self):
        self.assertEqual(
            output.out_folder(".", Path("/x")),
            (None, "保存位置「.」不存在，请重新选择文件夹"),
        )


class TargetPath(unittest.TestCase):
    NOW = datetime.datetime(2026, 8, 11, 9, 5, 7)

    def test_default_name_has_the_time_and_an_existing_report_is_never_overwritten(
        self,
    ):
        with tempfile.TemporaryDirectory() as d:
            folder = Path(d)
            first = output.target_path(folder, "", ".docx", self.NOW)
            self.assertEqual(first, folder / "报告_20260811-090507.docx")
            first.write_bytes(b"1")
            second = output.target_path(folder, "", ".docx", self.NOW)
            self.assertEqual(second, folder / "报告_20260811-090507_2.docx")
            second.write_bytes(b"2")
            self.assertEqual(
                output.target_path(folder, "", ".docx", self.NOW),
                folder / "报告_20260811-090507_3.docx",
            )
            self.assertEqual(
                output.target_path(folder, "", ".pdf", self.NOW),
                folder / "报告_20260811-090507.pdf",
            )

    def test_a_typed_name_is_cleaned_and_gets_the_extension_of_the_format(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(
                output.target_path(Path(d), "月/报.docx", ".pdf", self.NOW),
                Path(d) / "月报.pdf",
            )


class ToPdf(unittest.TestCase):
    def run_it(self, *, outcome=None, pdf_exists=True, **kw):
        d = tempfile.mkdtemp()
        docx, pdf = Path(d) / "报 告.docx", Path(d) / "报 告.pdf"
        if pdf_exists:
            pdf.write_bytes(b"%PDF")
        with (
            patch.object(output, "IS_WIN", True),
            patch.object(output.subprocess, "run") as run,
        ):
            if isinstance(outcome, BaseException):
                run.side_effect = outcome
            else:
                run.return_value = Completed(0 if outcome is None else outcome)
            result = output.to_pdf(docx, pdf, **kw)
        return result, run, docx, pdf

    def test_without_windows_it_says_word_or_wps_is_needed_and_starts_nothing(
        self,
    ):
        with (
            patch.object(output, "IS_WIN", False),
            patch.object(output.subprocess, "run") as run,
        ):
            self.assertEqual(
                output.to_pdf(Path("a.docx"), Path("a.pdf")),
                (False, "本机无法生成 PDF（需安装 Word 或 WPS）"),
            )
        run.assert_not_called()

    def test_powershell_gets_the_script_encoded_and_the_paths_through_the_environment(
        self,
    ):
        (ok, why), run, docx, pdf = self.run_it()
        self.assertEqual((ok, why), (True, ""))
        args, kw = run.call_args
        self.assertEqual(
            args[0][:4],
            ["powershell", "-NoProfile", "-NonInteractive", "-EncodedCommand"],
        )
        self.assertEqual(
            base64.b64decode(args[0][4]).decode("utf-16-le"), output._PDF_PS
        )
        self.assertEqual(
            (kw["env"]["SPM_SRC"], kw["env"]["SPM_DST"]), (str(docx), str(pdf))
        )
        self.assertIn("PATH", {k.upper() for k in kw["env"]})
        self.assertEqual(
            (kw["timeout"], kw["capture_output"], kw["creationflags"]),
            (180, True, output.NO_WINDOW),
        )

    def test_the_timeout_can_be_changed(self):
        _, run, _, _ = self.run_it(timeout=7)
        self.assertEqual(run.call_args[1]["timeout"], 7)

    def test_it_only_counts_when_the_script_succeeded_and_the_file_is_there(
        self,
    ):
        for outcome, exists in ((1, True), (0, False), (1, False)):
            with self.subTest(code=outcome, exists=exists):
                result, _, _, _ = self.run_it(
                    outcome=outcome, pdf_exists=exists
                )
                self.assertEqual(
                    result,
                    (
                        False,
                        "PDF 转换失败：本机未安装 Word 或 WPS，请改选 Word 格式",
                    ),
                )

    def test_a_hung_office_window_and_a_missing_powershell_are_told_apart(self):
        result, _, _, _ = self.run_it(
            outcome=subprocess.TimeoutExpired("powershell", 180)
        )
        self.assertEqual(
            result,
            (False, "PDF 转换超时：请关闭 Word / WPS 中的弹出窗口后重试"),
        )
        result, _, _, _ = self.run_it(outcome=OSError("no powershell"))
        self.assertEqual(result, (False, "PDF 转换失败：无法启动 PowerShell"))


if __name__ == "__main__":
    unittest.main()
