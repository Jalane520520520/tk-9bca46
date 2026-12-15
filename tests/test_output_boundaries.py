import base64
import datetime
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from spm_report import output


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


class Completed:
    def __init__(self, code=0):
        self.returncode = code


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


class Printers(unittest.TestCase):
    def setUp(self):
        self.saved = dict(output._PRINTERS)
        output._PRINTERS.update(at=-1e9, list=[])
        self.addCleanup(lambda: output._PRINTERS.update(self.saved))

    def listing(self, stdout):
        return MagicMock(return_value=SimpleNamespace(stdout=stdout))

    def test_not_windows_has_no_printers_and_asks_nothing(self):
        with (
            patch.object(output, "IS_WIN", False),
            patch.object(output.subprocess, "run") as run,
        ):
            self.assertEqual(output.printers(), [])
        run.assert_not_called()

    def test_the_default_printer_comes_first_and_nameless_entries_are_dropped(
        self,
    ):
        data = (
            '[{"Name":"HP 办公室","Default":false},{"Name":"Canon","Default":true},{"Name":"","Default":false},'
            '{"Default":false},{"Name":"PDF","Default":false}]'
        ).encode("utf-8")
        run = self.listing(data)
        with (
            patch.object(output, "IS_WIN", True),
            patch.object(output.subprocess, "run", run),
        ):
            self.assertEqual(output.printers(), ["Canon", "HP 办公室", "PDF"])
        args, kw = run.call_args
        self.assertEqual(
            args[0][:3], ["powershell", "-NoProfile", "-NonInteractive"]
        )
        self.assertIn("Win32_Printer", args[0][-1])
        self.assertEqual(
            (kw["timeout"], kw["capture_output"], kw["creationflags"]),
            (20, True, output.NO_WINDOW),
        )

    def test_one_printer_is_a_single_object_not_a_list(self):
        with (
            patch.object(output, "IS_WIN", True),
            patch.object(
                output.subprocess,
                "run",
                self.listing(b'{"Name":"Only","Default":true}'),
            ),
        ):
            self.assertEqual(output.printers(), ["Only"])

    def test_chinese_names_survive_and_bad_bytes_do_not_crash(self):
        with (
            patch.object(output, "IS_WIN", True),
            patch.object(
                output.subprocess,
                "run",
                self.listing(
                    '[{"Name":"东芝","Default":true}]'.encode("utf-8")
                ),
            ),
        ):
            self.assertEqual(output.printers(), ["东芝"])
        output._PRINTERS.update(at=-1e9)
        with (
            patch.object(output, "IS_WIN", True),
            patch.object(output.subprocess, "run", self.listing(b"\xff\xfe[]")),
        ):
            self.assertEqual(output.printers(), [])

    def test_nothing_printed_by_powershell_means_no_printers(self):
        with (
            patch.object(output, "IS_WIN", True),
            patch.object(output.subprocess, "run", self.listing(b"")),
        ):
            self.assertEqual(output.printers(), [])

    def test_a_failed_query_gives_an_empty_list_not_an_error(self):
        for failure in (
            OSError("no powershell"),
            subprocess.TimeoutExpired("powershell", 20),
        ):
            output._PRINTERS.update(at=-1e9)
            with (
                self.subTest(failure=type(failure).__name__),
                patch.object(output, "IS_WIN", True),
                patch.object(output.subprocess, "run", side_effect=failure),
            ):
                self.assertEqual(output.printers(), [])

    def test_the_answer_is_reused_for_a_minute_and_the_caller_cannot_change_it(
        self,
    ):
        clock = [1000.0]
        run = self.listing(b'[{"Name":"A","Default":true}]')
        with (
            patch.object(output, "IS_WIN", True),
            patch.object(output.subprocess, "run", run),
            patch.object(output.time, "monotonic", lambda: clock[0]),
        ):
            self.assertEqual(output.printers(), ["A"])
            clock[0] += 59.9
            again = output.printers()
            again.append("changed by the caller")
            self.assertEqual(output.printers(), ["A"])
            self.assertEqual(run.call_count, 1)
            clock[0] += 0.2
            self.assertEqual(output.printers(), ["A"])
            self.assertEqual(run.call_count, 2)
            self.assertEqual(output.printers(max_age=0), ["A"])
            self.assertEqual(run.call_count, 3)

    def test_a_failed_query_is_remembered_too_so_the_page_is_not_slowed_down(
        self,
    ):
        clock = [5000.0]
        with (
            patch.object(output, "IS_WIN", True),
            patch.object(
                output.subprocess, "run", side_effect=OSError("x")
            ) as run,
            patch.object(output.time, "monotonic", lambda: clock[0]),
        ):
            output.printers()
            output.printers()
        self.assertEqual(run.call_count, 1)


class ComPrint(unittest.TestCase):
    def run_it(self, outcome=0, **kw):
        with patch.object(output.subprocess, "run") as run:
            if isinstance(outcome, BaseException):
                run.side_effect = outcome
            else:
                run.return_value = Completed(outcome)
            result = output._com_print("C:/报 告.docx", "HP 办公室", **kw)
        return result, run

    def test_word_or_wps_prints_to_the_chosen_printer_through_the_environment(
        self,
    ):
        result, run = self.run_it()
        self.assertEqual(result, (True, ""))
        args, kw = run.call_args
        self.assertEqual(
            args[0][:4],
            ["powershell", "-NoProfile", "-NonInteractive", "-EncodedCommand"],
        )
        self.assertEqual(
            base64.b64decode(args[0][4]).decode("utf-16-le"), output._PRINT_PS
        )
        self.assertEqual(
            (kw["env"]["SPM_SRC"], kw["env"]["SPM_PRN"]),
            ("C:/报 告.docx", "HP 办公室"),
        )
        self.assertEqual(
            (kw["timeout"], kw["capture_output"], kw["creationflags"]),
            (180, True, output.NO_WINDOW),
        )
        self.assertEqual(self.run_it(timeout=9)[1].call_args[1]["timeout"], 9)

    def test_the_script_keeps_the_rest_of_the_environment(self):
        with patch.dict(output.os.environ, {"SPM_TEST_KEEP": "kept"}):
            _, run = self.run_it()
        self.assertEqual(run.call_args[1]["env"]["SPM_TEST_KEEP"], "kept")

    def test_the_script_puts_the_original_printer_back(self):
        self.assertIn("$was = $app.ActivePrinter", output._PRINT_PS)
        self.assertIn("$app.ActivePrinter = $was", output._PRINT_PS)

    def test_each_failure_has_its_own_message(self):
        self.assertEqual(
            self.run_it(1)[0],
            (
                False,
                "无法发送到打印机「HP 办公室」：请将其设为系统默认打印机，并在打印机中选择「默认打印机」后重试",
            ),
        )
        self.assertEqual(
            self.run_it(subprocess.TimeoutExpired("powershell", 180))[0],
            (
                False,
                "打印状态未确认：请检查 Word / WPS 或打印机是否有弹出窗口，请勿重复点击",
            ),
        )
        self.assertEqual(
            self.run_it(OSError("x"))[0],
            (False, "打印失败：无法启动 PowerShell"),
        )


class FakeThread:
    alive = False
    instances = []

    def __init__(self, target=None, daemon=None):
        self.target, self.daemon, self.joined = target, daemon, None
        FakeThread.instances.append(self)

    def start(self):
        self.target()

    def join(self, timeout=None):
        self.joined = timeout

    def is_alive(self):
        return FakeThread.alive


class PrintTo(unittest.TestCase):
    def setUp(self):
        FakeThread.alive, FakeThread.instances = False, []

    def run_it(self, shell_result, printers=("HP 办公室", "Canon")):
        windll = MagicMock()
        windll.shell32.ShellExecuteW.return_value = shell_result
        with (
            patch("ctypes.windll", windll, create=True),
            patch.object(output, "printers", return_value=list(printers)),
            patch.object(output.threading, "Thread", FakeThread),
            patch.object(
                output, "_com_print", return_value=(True, "via com")
            ) as com,
        ):
            result = output.print_to("C:/报告.docx", "HP 办公室")
        return result, windll.shell32.ShellExecuteW, com

    def test_an_unknown_printer_is_refused_before_anything_is_sent(self):
        windll = MagicMock()
        with (
            patch("ctypes.windll", windll, create=True),
            patch.object(output, "printers", return_value=["Canon"]),
        ):
            self.assertEqual(
                output.print_to("C:/a.docx", "HP 办公室"),
                (False, "未找到打印机「HP 办公室」，请重新选择"),
            )
        windll.shell32.ShellExecuteW.assert_not_called()

    def test_windows_print_to_is_tried_first_with_the_printer_name_in_quotes(
        self,
    ):
        result, shell, com = self.run_it(33)
        self.assertEqual(result, (True, ""))
        shell.assert_called_once_with(
            None, "printto", "C:/报告.docx", '"HP 办公室"', None, 0
        )
        com.assert_not_called()
        self.assertTrue(FakeThread.instances[0].daemon)
        self.assertEqual(FakeThread.instances[0].joined, 10)

    def test_when_windows_cannot_print_to_word_or_wps_does_it_itself(self):
        # ShellExecute returns a number up to 32 for an error; 11-11 WPS only registers "print", not "printto".
        for code in (32, 31, 2, 0):
            with self.subTest(code=code):
                result, _, com = self.run_it(code)
                self.assertEqual(result, (True, "via com"))
                com.assert_called_once_with("C:/报告.docx", "HP 办公室")

    def test_if_windows_does_not_answer_within_ten_seconds_nothing_else_is_sent(
        self,
    ):
        FakeThread.alive = True
        result, _, com = self.run_it(33)
        self.assertEqual(
            result,
            (False, "打印状态未确认，请先检查 Word 或打印窗口，勿重复点击"),
        )
        com.assert_not_called()


class FakeTk:
    def __init__(self, chosen=None, fail=None):
        self.chosen, self.fail, self.calls, self.root = (
            chosen,
            fail,
            {},
            MagicMock(),
        )
        outer = self

        class Dialog:
            @staticmethod
            def askdirectory(**kw):
                outer.calls = kw
                if outer.fail:
                    raise outer.fail
                return outer.chosen

        self.tkinter = SimpleNamespace(Tk=lambda: self.root, filedialog=Dialog)
        self.modules = {"tkinter": self.tkinter, "tkinter.filedialog": Dialog}


class PickFolder(unittest.TestCase):
    def test_a_window_supplied_by_the_desktop_app_is_used_with_the_start_folder(
        self,
    ):
        seen = []
        with patch.object(
            output,
            "FOLDER_PICKER",
            lambda initial: (seen.append(initial), ("D:/报告", ""))[1],
        ):
            self.assertEqual(output.pick_folder("C:/start"), ("D:/报告", ""))
            self.assertEqual(output.pick_folder(), ("D:/报告", ""))
        self.assertEqual(seen, ["C:/start", ""])

    def test_without_windows_it_asks_for_the_path_to_be_typed(self):
        with (
            patch.object(output, "FOLDER_PICKER", None),
            patch.object(output, "IS_WIN", False),
        ):
            self.assertEqual(
                output.pick_folder(),
                (None, "无法打开文件夹选择窗口，请直接输入保存路径"),
            )

    def test_the_chosen_folder_comes_back_and_the_window_is_in_front_and_closed(
        self,
    ):
        with tempfile.TemporaryDirectory() as start:
            tk = FakeTk(chosen="C:/报告/月报")
            with (
                patch.object(output, "FOLDER_PICKER", None),
                patch.object(output, "IS_WIN", True),
                patch.dict(sys.modules, tk.modules),
            ):
                self.assertEqual(
                    output.pick_folder(start), (str(Path("C:/报告/月报")), "")
                )
            self.assertEqual(
                tk.calls,
                {
                    "parent": tk.root,
                    "title": "选择报告保存的文件夹",
                    "initialdir": start,
                },
            )
            tk.root.withdraw.assert_called_once_with()
            tk.root.attributes.assert_called_once_with("-topmost", True)
            tk.root.destroy.assert_called_once_with()

    def test_a_start_folder_that_does_not_exist_is_not_offered(self):
        for initial in ("", "C:/没有这个文件夹"):
            with self.subTest(initial=initial):
                tk = FakeTk(chosen="")
                with (
                    patch.object(output, "FOLDER_PICKER", None),
                    patch.object(output, "IS_WIN", True),
                    patch.dict(sys.modules, tk.modules),
                ):
                    output.pick_folder(initial)
                self.assertIsNone(tk.calls["initialdir"])

    def test_cancel_is_not_an_error(self):
        for answer in ("", None):
            tk = FakeTk(chosen=answer)
            with (
                patch.object(output, "FOLDER_PICKER", None),
                patch.object(output, "IS_WIN", True),
                patch.dict(sys.modules, tk.modules),
            ):
                self.assertEqual(output.pick_folder(), (None, ""))

    def test_a_window_that_cannot_open_says_to_type_the_path(self):
        tk = FakeTk(fail=RuntimeError("no display"))
        with (
            patch.object(output, "FOLDER_PICKER", None),
            patch.object(output, "IS_WIN", True),
            patch.dict(sys.modules, tk.modules),
        ):
            self.assertEqual(
                output.pick_folder(),
                (None, "无法打开文件夹选择窗口，请直接输入保存路径"),
            )

    def test_a_window_still_open_after_ten_minutes_is_given_up_on(self):
        FakeThread.alive, FakeThread.instances = True, []
        tk = FakeTk(chosen="C:/x")
        with (
            patch.object(output, "FOLDER_PICKER", None),
            patch.object(output, "IS_WIN", True),
            patch.dict(sys.modules, tk.modules),
            patch.object(output.threading, "Thread", FakeThread),
        ):
            self.assertEqual(
                output.pick_folder(),
                (None, "无法打开文件夹选择窗口，请直接输入保存路径"),
            )
        self.assertEqual(FakeThread.instances[0].joined, 600)
        self.assertTrue(FakeThread.instances[0].daemon)
        FakeThread.alive = False


if __name__ == "__main__":
    unittest.main()
