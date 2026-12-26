import dataclasses
import datetime
import sys
import tempfile
import unittest
from pathlib import Path

from docx import Document

from spm_report import page_plan as pp
from spm_report import (
    render_layout,
    web_form,
    web_main_page,
    web_post_report,
    web_report,
)
from spm_report import render_report as rr
from spm_report.config import ReportConfig, load_report
from spm_report.model import Machine, Reading
from tests.report_support import plan_pages, selection_of
from tests.web_support import make_report, preview_data

LONG = "主齿轮箱输入轴远电机端轴承座水平方向（MP：A1）补充说明测点名称很长"


def readings(n, name="短名"):
    t = datetime.datetime(2026, 8, 11, 14, 35)
    return [
        Reading(f"P-{i:02d}", name, "HDm", -18.7, "HDn", t) for i in range(n)
    ]


class WrapTest(unittest.TestCase):
    def test_short_text_stays_one_line(self):
        self.assertEqual(
            render_layout.wrap_text("YM-7001A-01", render_layout.WIDTHS[0], 9),
            ["YM-7001A-01"],
        )
        self.assertEqual(
            render_layout.row_lines(
                [
                    "YM-7001-01",
                    "主齿轮箱输入轴远电机端（MP：A1）",
                    "HDm",
                    "HDn",
                    "-18.70",
                    "2026-08-11 14:35",
                ],
                False,
            ),
            1,
        )

    def test_long_name_wraps_without_losing_text(self):
        lines = render_layout.wrap_text(LONG, render_layout.WIDTHS[1], 8)
        self.assertGreater(len(lines), 1)
        self.assertEqual("".join(lines), LONG)

    def test_word_row_height_grows_for_long_name(self):
        with tempfile.TemporaryDirectory() as d:
            m = Machine("M1", "M1", "设备")
            out = Path(d) / "r.docx"
            rr.build_report(
                selection_of([(m, readings(1, LONG))], items=["HDm"]),
                load_report(),
                out,
            )
            row = Document(str(out)).tables[-1].rows[1]
            h = row._tr.trPr.find(
                "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}trHeight"
            )
            self.assertGreater(
                int(
                    h.get(
                        "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}val"
                    )
                ),
                render_layout.ROW_TW[False],
            )
            self.assertIsNotNone(
                row._tr.trPr.find(
                    "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}cantSplit"
                )
            )
            self.assertIn(LONG, row.cells[1].text)

    def test_word_grid_matches_wrap_widths(self):
        """Windows WPS uses tblGrid: cell widths alone left names in equal narrow columns."""
        with tempfile.TemporaryDirectory() as d:
            out = Path(d) / "r.docx"
            rr.build_report(
                selection_of(
                    [(Machine("M1", "M1", "设备"), readings(1, LONG))],
                    items=["HDm"],
                ),
                load_report(),
                out,
            )
            table = Document(str(out)).tables[-1]
            for column, expected in zip(table.columns, render_layout.WIDTHS):
                self.assertAlmostEqual(column.width.cm, expected, places=2)

    def test_long_names_take_more_pages(self):
        def pages(rows_of_first):
            # Two Machines, so the first is not the last; one Alarm-value line, no warning.
            machines = [
                (Machine("1", "A", "甲"), rows_of_first),
                (Machine("2", "B", "乙"), []),
            ]
            first = plan_pages(
                machines,
                ReportConfig(),
                ["HDm"],
                alarm_values={"HDm": {"预警": 100.0}},
            )[0]
            return first[1]

        short, long = pages(readings(24)), pages(readings(24, LONG))
        self.assertEqual(short, 1)
        self.assertGreater(long, short)


class FeedbackWebTest(unittest.TestCase):
    def setUp(self):
        from spm_report import ui_settings, web, web_state
        from spm_report.config import load_settings
        from spm_report.sources import make_source

        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.old = ui_settings.PATH
        ui_settings.PATH = Path(self.tmp.name) / "ui.json"
        self.addCleanup(setattr, ui_settings, "PATH", self.old)
        web_state.STATE["settings"] = load_settings()
        web_state.STATE["source"] = make_source(
            web_state.STATE["settings"], "csv"
        )
        self.web, self.ui = web, ui_settings
        self.form = {
            "db": ["BONM"],
            "machine": ["YM-7001"],
            "item": ["HDm", "速度 RMS"],
            "period": ["latest"],
        }

    def test_labels_and_hint(self):
        page = web_main_page.main_page(("admin", "admin")).decode("utf-8")
        for text in (
            "<b>时间间隔</b>",
            ">只一条最新值<",
            ">时间段<",
            "<b>测量值（可勾选）</b>",
            "请确保软件内测量结果有数据，如果测点异常、无数据，报告会显示为“...”。",
            ">整数</option>",
            ">两位小数</option>",
        ):
            self.assertIn(text, page)
        for old in ("只出最新一次", "一段时间", "和 SPM 一样"):
            self.assertNotIn(old, page)

    def test_blank_title_saved_warned_and_generated(self):
        web_form.save_admin_settings(
            web_form.read_request(dict(self.form, title=[""]))
        )
        self.assertEqual(self.ui.load()["title"], "")
        page = web_main_page.main_page(("admin", "admin")).decode("utf-8")
        self.assertIn("id=titlewarn>", page)
        self.assertIn("表头为空", page)
        d = preview_data(dict(self.form, title=[""]))
        self.assertNotIn("旋转机械振动测量报告", d["html"])
        web_form.save_admin_settings(
            web_form.read_request(dict(self.form, title=["我的表头"]))
        )
        self.assertIn(
            "id=titlewarn hidden>",
            web_main_page.main_page(("admin", "admin")).decode("utf-8"),
        )

    def test_integer_rounds_every_value(self):
        t = datetime.datetime(2026, 8, 11)
        rows = pp.table_rows(
            [
                Reading("P", "n", "速度 RMS", 0.02, "mm/sec", t),
                Reading("P", "n", "HDm", -18.7, "HDn", t),
            ],
            ["HDm", "速度 RMS"],
            decimals=0,
        )
        self.assertEqual([r[4] for r in rows], ["-19", "0"])


if __name__ == "__main__":
    unittest.main()


class OutputChoicesTest(unittest.TestCase):
    def setUp(self):
        from spm_report import output, web, web_state
        from spm_report.config import load_settings
        from spm_report.sources import make_source

        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.d = Path(self.tmp.name)
        web_state.STATE["settings"] = dataclasses.replace(
            load_settings(), output_dir=self.d / "default"
        )
        web_state.STATE["settings"].output_dir.mkdir()
        web_state.STATE["source"] = make_source(
            web_state.STATE["settings"], "csv"
        )
        web_state.STATE["made"] = {}
        self.web, self.output = web, output
        self.form = {
            "db": ["BONM"],
            "machine": ["YM-7001"],
            "item": ["HDm"],
            "period": ["latest"],
        }

    def test_name_cleaning_and_no_overwrite(self):
        self.assertEqual(
            self.output.clean_name(" 1号:机组*报告?.docx "), "1号机组报告"
        )
        now = datetime.datetime(2026, 11, 9, 8, 0)
        (self.d / "月报.docx").write_text("old")
        self.assertEqual(
            self.output.target_path(self.d, "月报", ".docx", now).name,
            "月报_2.docx",
        )
        self.assertEqual(
            self.output.target_path(self.d, "", ".pdf", now).name,
            "报告_20261109-080000.pdf",
        )

    def test_chosen_folder_and_name(self):
        mine = self.d / "我的报告"
        mine.mkdir()
        got, why = make_report(
            ("admin", "admin"),
            dict(self.form, outdir=[str(mine)], fname=["三号机月报"]),
        )
        self.assertEqual(why, "")
        self.assertEqual(got[0], mine / "三号机月报.docx")
        self.assertTrue(got[0].exists())
        self.assertEqual(
            web_report.made_file("三号机月报.docx", ("admin", "admin")), got[0]
        )

    def test_missing_folder_is_refused_not_redirected(self):
        got, why = make_report(
            ("admin", "admin"),
            dict(self.form, outdir=[str(self.d / "没有这个")]),
        )
        self.assertIsNone(got)
        self.assertIn("不存在", why)
        self.assertEqual(list((self.d / "default").iterdir()), [])

    def test_pdf_never_invokes_office(self):
        from unittest.mock import patch

        with patch.object(
            self.output, "to_pdf", side_effect=AssertionError("Office invoked")
        ):
            got, why = make_report(
                ("admin", "admin"), dict(self.form, fmt=["pdf"])
            )
        self.assertEqual(why, "")
        self.assertTrue(got[0].read_bytes().startswith(b"%PDF-"))
        self.assertFalse(list((self.d / "default").glob("*.docx")))

    def test_pdf_success_keeps_only_pdf(self):
        got, why = make_report(
            ("admin", "admin"), dict(self.form, fmt=["pdf"], fname=["周报"])
        )
        self.assertEqual(why, "")
        self.assertEqual(got[0].name, "周报.pdf")
        self.assertEqual(
            [p.name for p in (self.d / "default").iterdir()], ["周报.pdf"]
        )

    def test_made_file_rejects_other_files(self):
        (self.d / "default" / "users.json").write_text("{}")
        for bad in ("users.json", "../x.docx", ""):
            self.assertIsNone(web_report.made_file(bad, ("admin", "admin")))

    def test_printer_passed_through(self):
        from unittest.mock import patch

        with (
            patch.object(sys, "platform", "win32"),
            patch.object(
                self.output, "print_to", return_value=(True, "")
            ) as pt,
        ):
            self.assertEqual(
                web_post_report.print_file("r.docx", "办公室打印机"), (True, "")
            )
        pt.assert_called_once_with("r.docx", "办公室打印机")

    def test_unknown_printer_refused(self):
        from unittest.mock import patch

        with patch.object(self.output, "printers", return_value=["A"]):
            ok, why = self.output.print_to("r.docx", "不存在的打印机")
        self.assertFalse(ok)
        self.assertIn("未找到打印机", why)

    def test_printto_missing_falls_back_to_office_print(self):
        """11-11 无影：WPS 的 .docx 没有「打印到」，要改用 WPS 自己打到选的那台。"""
        import ctypes
        from unittest.mock import MagicMock, patch

        dll = MagicMock()
        dll.shell32.ShellExecuteW.return_value = 31  # SE_ERR_NOASSOC
        with (
            patch.object(
                self.output, "printers", return_value=["Microsoft Print to PDF"]
            ),
            patch.object(ctypes, "windll", dll, create=True),
            patch.object(
                self.output, "_com_print", return_value=(True, "")
            ) as cp,
        ):
            self.assertEqual(
                self.output.print_to("r.docx", "Microsoft Print to PDF"),
                (True, ""),
            )
        cp.assert_called_once_with("r.docx", "Microsoft Print to PDF")

    def test_printto_ok_skips_fallback(self):
        import ctypes
        from unittest.mock import MagicMock, patch

        dll = MagicMock()
        dll.shell32.ShellExecuteW.return_value = 42
        with (
            patch.object(self.output, "printers", return_value=["A"]),
            patch.object(ctypes, "windll", dll, create=True),
            patch.object(self.output, "_com_print") as cp,
        ):
            self.assertEqual(self.output.print_to("r.docx", "A"), (True, ""))
        cp.assert_not_called()

    def test_com_print_restores_printer_and_passes_name_by_env(self):
        from unittest.mock import MagicMock, patch

        self.assertIn("$app.ActivePrinter = $was", self.output._PRINT_PS)
        with patch.object(
            self.output.subprocess, "run", return_value=MagicMock(returncode=0)
        ) as run:
            self.assertEqual(
                self.output._com_print("C:/报告 1.docx", "办公室 打印机"),
                (True, ""),
            )
        env = run.call_args.kwargs["env"]
        self.assertEqual(
            (env["SPM_SRC"], env["SPM_PRN"]),
            ("C:/报告 1.docx", "办公室 打印机"),
        )
        with patch.object(
            self.output.subprocess, "run", return_value=MagicMock(returncode=1)
        ):
            ok, why = self.output._com_print("r.docx", "A")
        self.assertFalse(ok)
        self.assertIn("设为系统默认打印机", why)

    def test_output_section_on_page(self):
        page = web_main_page.main_page(("admin", "admin")).decode("utf-8")
        for text in (
            "<b>输出</b>",
            "name=fmt value=pdf",
            "name=fname",
            "id=pickdir",
            "name=printer",
            ">默认打印机<",
            "id=prbtn",
            "id=printstatus",
            "aria-live=polite",
        ):
            self.assertIn(text, page)


class BlankTitleOverHttpTest(unittest.TestCase):
    def test_blank_title_survives_http_form(self):
        import http.client
        import threading
        import urllib.parse

        from spm_report import auth, ui_settings, web

        with tempfile.TemporaryDirectory() as d:
            old = (auth.USERS_PATH, ui_settings.PATH)
            auth.USERS_PATH, ui_settings.PATH = (
                Path(d) / "u.json",
                Path(d) / "ui.json",
            )
            try:
                auth.set_password("admin", "pw-123456", role="admin")
                httpd = web.serve("csv", port=0, open_browser=False)
                threading.Thread(
                    target=httpd.serve_forever, daemon=True
                ).start()
                port = httpd.server_address[1]

                def req(path, form, ck=""):
                    c = http.client.HTTPConnection(
                        "127.0.0.1", port, timeout=20
                    )
                    c.request(
                        "POST",
                        path,
                        urllib.parse.urlencode(form, doseq=True),
                        {
                            "Content-Type": "application/x-www-form-urlencoded",
                            "Cookie": ck,
                        },
                    )
                    r = c.getresponse()
                    return (r.getheader("Set-Cookie") or "").split(";")[
                        0
                    ], r.read().decode("utf-8")

                ck, _ = req(
                    "/login", {"user": "admin", "password": "pw-123456"}
                )
                form = {
                    "db": "BONM",
                    "machine": "YM-7001",
                    "item": "HDm",
                    "period": "latest",
                    "title": "",
                }
                _, body = req("/preview", form, ck)
                self.assertNotIn("旋转机械振动测量报告", body)
                self.assertEqual(ui_settings.load()["title"], "")
                httpd.shutdown()
            finally:
                auth.USERS_PATH, ui_settings.PATH = old
