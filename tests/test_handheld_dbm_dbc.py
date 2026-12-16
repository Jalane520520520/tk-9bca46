"""手持仪器（或手输）的 dBm、dBc：存在 MEASRES.dBm_dBc，dBc * 256 + dBm，空是 NULL。
真实样本只有一条：1804 = dBm 12、dBc 7。负数、低字节 ≥ 128 没见过，不读。"""

import datetime
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from docx import Document

from spm_report import decode, web
from spm_report.config import load_report
from spm_report.measurement_catalog import display_groups
from spm_report.render_report import build_report, table_rows
from spm_report.sources.unit_log import UnitLog
from tests.rows_per_point_support import form, preview_rows, source
from tests.test_unit_log import line

NEW_T = "2024-07-23 09:53"
FIRST, FIRST_T = datetime.datetime(2024, 8, 1, 14, 5), "2024-08-01 14:05"
SECOND, SECOND_T = datetime.datetime(2024, 8, 3, 9, 30), "2024-08-03 09:30"
SHOCK_SIX = ("HDm", "HDc", "LR", "HR", "dBm", "dBc")


def handheld(src, point, at, packed):
    src._conns["SITEDB"].execute(
        "INSERT INTO MEASRES (MrMpIntno, MrDateTime, dBm_dBc) VALUES (?,?,?)",
        (point, at.isoformat(" "), packed),
    )


class UnpackTest(unittest.TestCase):
    def test_the_one_real_sample(self):
        self.assertEqual(decode.unpack_dbm_dbc(1804), {"dBm": 12, "dBc": 7})

    def test_only_values_whose_storage_is_known_are_read(self):
        self.assertEqual(decode.unpack_dbm_dbc(0), {"dBm": 0, "dBc": 0})
        self.assertEqual(
            decode.unpack_dbm_dbc(127 * 256 + 127), {"dBm": 127, "dBc": 127}
        )
        for packed in (None, -1, -1804, 7 * 256 + 128, 7 * 256 + 255, 32768):
            self.assertEqual(decode.unpack_dbm_dbc(packed), {}, packed)


class HandheldReportTest(unittest.TestCase):
    def report(self, f, src, preview=True):
        """和 test_rows_per_point 一样的报告，只是不读 PDF（pypdf 不在 uv.lock）。
        preview：预览里长名称会折行，preview_rows 拼不回来，这时不比预览。"""
        with patch.dict(web.STATE, {"source": src}):
            picked, problem = web.selection(f)
            self.assertEqual(problem, "")
            page = web.preview_data(f)
        devices, items, decimals, every, th = picked
        machine = devices[0][0]
        rows = table_rows(devices[0][1], items, decimals, every, th(machine.no))
        with tempfile.TemporaryDirectory() as tmp:
            word = build_report(
                devices,
                load_report(),
                Path(tmp) / "a.docx",
                items=items,
                decimals=decimals,
                every=every,
                thresholds=th,
            )
            doc = Document(str(word))
            in_word = [[c.text for c in r.cells] for r in doc.tables[1].rows][
                1:
            ]
        self.assertEqual(in_word, rows)
        if preview:
            self.assertEqual(
                [r for r in rows if any(r)], preview_rows(page["html"])
            )
        point, out = "", []
        for r in rows:
            point = r[0] or point
            out.append((point[-2:], r[2], r[3], r[4], r[5]))
        return out

    def page(self, src):
        return web._db_section(src, "SITEDB", {}, "admin")[1]

    def tickable(self, src):
        page = self.page(src)
        return [
            lb
            for lb in SHOCK_SIX
            if f"value='{lb}'" in page and f"value='{lb}' disabled" not in page
        ]

    def site(self):
        """测点 01 在线测过 HDm/HDc（NEW），测点 04 有轴承温度（MEASRES.Alt1，dBm_dBc 是 NULL）。"""
        from tests.rows_per_point_support import NEW, OLD, SHOCK

        return source({1: [(SHOCK, NEW)], 4: []}, temperature=(4, OLD))

    def test_1804_is_tickable_and_reported_as_12_and_7_with_its_time(self):
        src = self.site()
        handheld(src, 1, FIRST, 1804)
        self.assertEqual(self.tickable(src), ["HDm", "HDc", "dBm", "dBc"])
        self.assertEqual(
            self.report(form(["HDm", "dBm", "dBc"]), src),
            [
                ("01", "HDm", "HDn", "35.00", NEW_T),
                ("01", "dBm", "", "12.00", FIRST_T),
                ("01", "dBc", "", "7.00", FIRST_T),
                ("04", "", "", "...", "—"),
            ],
        )

    def test_without_a_readable_value_dbm_and_dbc_stay_grey(self):
        src = self.site()
        self.assertEqual(self.tickable(src), ["HDm", "HDc"])
        for packed in (-1, 7 * 256 + 200, None):
            handheld(src, 1, FIRST, packed)
        src._cache.clear()
        self.assertEqual(self.tickable(src), ["HDm", "HDc"])
        rows = src.readings("SITEDB", src.list_machines("SITEDB")[0])
        self.assertEqual(
            {r.technique for r in rows}, {"HDm", "HDc", "轴承温度"}
        )

    def test_unreadable_rows_are_skipped_and_readable_ones_kept(self):
        src = self.site()
        handheld(src, 1, FIRST, 1804)
        handheld(src, 1, SECOND, -1)
        handheld(src, 1, SECOND, 7 * 256 + 128)
        self.assertEqual(
            self.report(form(["dBm", "dBc"], "2024/08/01", "2024/08/05"), src),
            [
                ("01", "dBm", "", "12.00", FIRST_T),
                ("01", "dBc", "", "7.00", FIRST_T),
                ("04", "", "", "...", "—"),
            ],
        )

    def test_newest_and_date_range_like_the_other_items(self):
        src = self.site()
        handheld(src, 1, FIRST, 1804)
        handheld(src, 1, SECOND, 10 * 256 + 5)
        self.assertEqual(
            self.report(form(["dBm", "dBc"]), src),
            [
                ("01", "dBm", "", "5.00", SECOND_T),
                ("01", "dBc", "", "10.00", SECOND_T),
                ("04", "", "", "...", "—"),
            ],
        )
        self.assertEqual(
            self.report(form(["dBm", "dBc"], "2024/08/01", "2024/08/02"), src),
            [
                ("01", "dBm", "", "12.00", FIRST_T),
                ("01", "dBc", "", "7.00", FIRST_T),
                ("04", "", "", "...", "—"),
            ],
        )
        self.assertEqual(
            self.report(form(["dBm", "dBc"], "2024/08/01", "2024/08/31"), src),
            [
                ("01", "dBm", "", "5.00", SECOND_T),
                ("01", "dBm", "", "12.00", FIRST_T),
                ("01", "dBc", "", "10.00", SECOND_T),
                ("01", "dBc", "", "7.00", FIRST_T),
                ("04", "", "", "...", "—"),
            ],
        )
        self.assertEqual(
            self.report(form(["dBm", "dBc"], "2024/09/01", "2024/09/30"), src),
            [
                ("01", "dBm", "", "...", "—"),
                ("01", "dBc", "", "...", "—"),
                ("04", "", "", "...", "—"),
            ],
        )

    def test_machine_with_only_handheld_readings_is_listed(self):
        """设备表里没有这个编号、只有手持读数：和只有轴承温度的一样要列出来。"""
        src = self.site()
        db = src._conns["SITEDB"]
        db.execute(
            "INSERT INTO MPKT VALUES (20, 'TJ-01', '  TJ', '轴承座', NULL)"
        )
        handheld(src, 20, FIRST, 1804)
        machines = {m.no: m for m in src.list_machines("SITEDB")}
        self.assertIn("TJ", machines)
        self.assertTrue(web.has_data(src, "SITEDB", machines["TJ"]))
        self.assertEqual(
            self.report(dict(form(["dBm", "dBc"]), machine=["TJ"]), src),
            [
                ("01", "dBm", "", "12.00", FIRST_T),
                ("01", "dBc", "", "7.00", FIRST_T),
            ],
        )

    def test_both_sources_give_one_tick_box_each(self):
        """测点 01 在线记录（NEW，HDm 35、HDc 7）在单元日志里对得上，另有一条手持读数。"""
        src = self.site()
        handheld(src, 1, FIRST, 1804)
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        utc = datetime.datetime(2024, 7, 23, 1, 53)
        Path(folder.name, "CU_1.json").write_text(
            line(utc, (35, 7, 40.5, 20.25), point=1) + "\n", encoding="utf-8"
        )
        src.unit_log = UnitLog([folder.name])
        shock = next(
            g
            for g in display_groups(src.measurement_catalog("SITEDB"))
            if g["name"] == "冲击脉冲"
        )
        self.assertEqual(
            [(v["label"], v["supported"]) for v in shock["values"]],
            [
                ("HDm", True),
                ("HDc", True),
                ("LR", False),
                ("HR", False),
                ("dBm", True),
                ("dBc", True),
            ],
        )
        page = self.page(src)
        self.assertEqual(page.count("value='dBm'"), 1)
        self.assertEqual(page.count("value='dBc'"), 1)
        # 同一测点两处来的 dBm：报告和两个测量设置测同一项时一样分开列，较新的在前
        self.assertEqual(
            self.report(
                form(["dBm", "dBc"], "2024/07/01", "2024/08/31"),
                src,
                preview=False,
            ),
            [
                ("01", "dBm", "", "12.00", FIRST_T),
                ("01", "dBm（高清冲击脉冲）", "", "40.50", NEW_T),
                ("01", "dBc", "", "7.00", FIRST_T),
                ("01", "dBc（高清冲击脉冲）", "", "20.25", NEW_T),
                ("04", "", "", "...", "—"),
            ],
        )


if __name__ == "__main__":
    unittest.main()
