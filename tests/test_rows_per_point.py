import datetime
import html
import re
import sqlite3
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pypdf
from docx import Document

from spm_report import decode, quick, web
from spm_report.config import Settings, load_report
from spm_report.render_pdf import build_pdf
from spm_report.render_report import (
    WARN,
    build_report,
    estimate_report_pages,
    table_rows,
)
from spm_report.sources import sql
from spm_report.sources.sql import SqlSource, load_queries
from tests.records import record
from tests.test_grey_list import settings_blob

OLD, NEW = (
    datetime.datetime(2024, 7, 17, 10, 23),
    datetime.datetime(2024, 7, 23, 9, 53),
)
OLD_T, NEW_T = "2024-07-17 10:23", "2024-07-23 09:53"
MAY, MAY_T = datetime.datetime(2024, 5, 6, 8, 30), "2024-05-06 08:30"
SHOCK = (decode.SHOCK, "高清冲击脉冲", {"RPM": 1494, "HDm": 35, "HDc": 7})
SHOCK_40 = (decode.SHOCK, "高清冲击脉冲", {"RPM": 1494, "HDm": 40, "HDc": 9})
SPEED = (
    decode.VIBRATION,
    "振动速度",
    {
        "RPM": 1494,
        "位移Rms": 1,
        "速度Rms": 2,
        "加速度Rms": 3,
        "速度峰值": 4,
        "速度峰峰值": 5,
    },
)
ENVELOPE = (decode.ENVELOPE, "高清包络", {"RPM": 1494, "HDrp": 21})
ITEMS = [
    "HDm",
    "HDc",
    "位移 Rms",
    "速度 RMS",
    "加速度 Rms",
    "速度峰值",
    "速度峰峰值",
    "HDrp",
    "轴承温度",
]
SPEED_ROWS = [
    ("位移 Rms", "1.00"),
    ("速度 RMS", "2.00"),
    ("加速度 Rms", "3.00"),
    ("速度峰值", "4.00"),
    ("速度峰峰值", "5.00"),
]
# 和现场 A-0001 一样：每个测点测的东西不同，05 只有包络，06 什么都没有
SITE = {
    1: [(SHOCK, OLD), (SHOCK, NEW)],
    2: [(SPEED, NEW), (ENVELOPE, OLD)],
    3: [(SHOCK, OLD)],
    4: [(SPEED, NEW), (ENVELOPE, NEW), (SHOCK, NEW)],
    5: [(ENVELOPE, OLD), (ENVELOPE, NEW)],
    6: [],
}
sqlite3.register_converter(
    "STAMP", lambda b: datetime.datetime.fromisoformat(b.decode())
)


def stored(values):
    return (
        bytes.fromhex("0001000902")
        if "HDm" in values and "HDc" not in values
        else None
    )


def source(site=SITE, temperature=(4, OLD), broken=(), old_table=True):
    db = sqlite3.connect(":memory:", detect_types=sqlite3.PARSE_DECLTYPES)
    db.executescript("""
        CREATE TABLE COMPREG (CompNumber TEXT, CompName TEXT);
        CREATE TABLE MPKT (MpIntno INT, MpNumber TEXT, MpCompno TEXT, MpName TEXT, MpData BLOB);
        CREATE TABLE MPKT_TECH (MpktInt INT, AssInt INT, TechType INT, TechName TEXT);
        CREATE TABLE measva (MpktInt INT, AssignmentInt INT, DateTime STAMP, SymCache BLOB);
        CREATE TABLE MEASRES (MrMpIntno INT, MrDateTime STAMP, Alt1 REAL);
        INSERT INTO COMPREG VALUES ('   A-0001', '试验台');
    """)
    if old_table:
        db.execute(
            "CREATE TABLE MR_OLD3 (MpktInt INT, AssInt INT, StartDT STAMP, SymCache BLOB)"
        )
    db.create_function("OBJECT_ID", 1, lambda name: 1 if old_table else None)
    for point, saved in site.items():
        db.execute(
            "INSERT INTO MPKT VALUES (?,?,?,?,?)",
            (
                point,
                f"A-0001-0{point}",
                "   A-0001",
                f"点{point}",
                settings_blob("轴承温度", "摄氏度"),
            ),
        )
        for family, title, values in {s[1]: s for s, _ in saved}.values():
            db.execute(
                "INSERT INTO MPKT_TECH VALUES (?,?,6,?)",
                (point, family + 1, title),
            )
        for (family, title, values), at in saved:
            marker = (
                bytes.fromhex("ffffffffff")
                if (point, at) in broken
                else stored(values)
            )
            db.execute(
                "INSERT INTO measva VALUES (?,?,?,?)",
                (
                    point,
                    family + 1,
                    at.isoformat(" "),
                    record(
                        family,
                        title,
                        values,
                        family + 1,
                        marker=marker,
                        measured_at=at,
                    ),
                ),
            )
    if temperature:
        point, at = temperature
        db.execute("INSERT INTO MPKT_TECH VALUES (?,0,9,'轴承温度')", (point,))
        db.execute(
            "INSERT INTO MEASRES VALUES (?,?,30.9)", (point, at.isoformat(" "))
        )
    src = SqlSource(Settings(databases=["SITEDB"]), load_queries())
    src._conns["SITEDB"] = db
    return src


def add_point(
    src, point, machine, number, saved=(), technique=None, temperature=None
):
    db = src._conns["SITEDB"]
    db.execute(
        "INSERT INTO MPKT VALUES (?,?,?,?,?)",
        (point, number, machine, "轴承座", settings_blob("轴承温度", "摄氏度")),
    )
    for (family, title, values), at in saved:
        db.execute(
            "INSERT INTO MPKT_TECH VALUES (?,?,6,?)", (point, family + 1, title)
        )
        db.execute(
            "INSERT INTO measva VALUES (?,?,?,?)",
            (
                point,
                family + 1,
                at.isoformat(" "),
                record(family, title, values, family + 1, measured_at=at),
            ),
        )
    if technique:
        db.execute("INSERT INTO MPKT_TECH VALUES (?,7,6,?)", (point, technique))
    if temperature:
        db.execute("INSERT INTO MPKT_TECH VALUES (?,0,9,'轴承温度')", (point,))
        db.execute(
            "INSERT INTO MEASRES VALUES (?,?,?)",
            (point, NEW.isoformat(" "), temperature),
        )


def add_old(src, point, saved):
    for (family, title, values), at in saved:
        src._conns["SITEDB"].execute(
            "INSERT INTO MR_OLD3 VALUES (?,?,?,?)",
            (
                point,
                family + 1,
                at.isoformat(" "),
                record(
                    family,
                    title,
                    values,
                    family + 1,
                    marker=stored(values),
                    measured_at=at,
                ),
            ),
        )


def form(items=ITEMS, day_from=None, day_to=None, limits="{}"):
    f = {
        "db": ["SITEDB"],
        "machine": ["A-0001"],
        "item": list(items),
        "period": ["range" if day_from else "latest"],
        "th_all": ['{"": %s}' % limits],
    }
    return dict(f, date_from=[day_from], date_to=[day_to]) if day_from else f


def preview_rows(page):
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
        [line.get(round(x, 3), "") for x in web._COL_X]
        for _, line in sorted(lines.items())
    ]


class RowsPerPointTest(unittest.TestCase):
    def report(self, f, src=None):
        src = src or source()
        with patch.dict(web.STATE, {"source": src}):
            picked, problem = web.selection(f)
            self.assertEqual(problem, "")
            page = web.preview_data(f)
            estimate = web.estimate_text(f)["total"]
        devices, items, decimals, every, th = picked
        with tempfile.TemporaryDirectory() as tmp:
            kw = dict(
                items=items, decimals=decimals, every=every, thresholds=th
            )
            word = build_report(
                devices, load_report(), Path(tmp) / "a.docx", **kw
            )
            doc = Document(str(word))
            self.assertIn(
                devices[0][0].name, "".join(doc.element.body.itertext())
            )
            rows = [[c.text for c in r.cells] for r in doc.tables[1].rows][1:]
            pdf = pypdf.PdfReader(
                str(
                    build_pdf(devices, load_report(), Path(tmp) / "a.pdf", **kw)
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
                        devices, load_report(), items, decimals, th, every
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

    def test_latest_value_lists_only_what_each_point_has_ever_measured(self):
        rows = self.report(form())
        self.assertEqual(
            self.seen(rows),
            [("01", "HDm", "35.00", NEW_T), ("01", "HDc", "7.00", NEW_T)]
            + [("02", name, v, NEW_T) for name, v in SPEED_ROWS]
            + [("02", "HDrp", "21.00", OLD_T)]
            + [("03", "HDm", "35.00", OLD_T), ("03", "HDc", "7.00", OLD_T)]
            + [("04", "HDm", "35.00", NEW_T), ("04", "HDc", "7.00", NEW_T)]
            + [("04", name, v, NEW_T) for name, v in SPEED_ROWS]
            + [
                ("04", "HDrp", "21.00", NEW_T),
                ("04", "轴承温度", "30.90", OLD_T),
            ]
            + [("05", "HDrp", "21.00", NEW_T), ("06", "", "...", "—")],
        )
        self.assertEqual(len(rows), 21)
        self.assertEqual(
            [r[:2] for r in rows if r[0]],
            [[f"A-0001-0{n}", f"点{n}"] for n in range(1, 7)],
        )

    def test_item_measured_before_but_not_in_the_period_keeps_one_row_with_three_dots(
        self,
    ):
        rows = self.report(form(day_from="2024/07/20", day_to="2024/07/25"))
        self.assertEqual(
            self.seen(rows),
            [("01", "HDm", "35.00", NEW_T), ("01", "HDc", "7.00", NEW_T)]
            + [("02", name, v, NEW_T) for name, v in SPEED_ROWS]
            + [("02", "HDrp", "...", "—")]
            + [("03", "HDm", "...", "—"), ("03", "HDc", "...", "—")]
            + [("04", "HDm", "35.00", NEW_T), ("04", "HDc", "7.00", NEW_T)]
            + [("04", name, v, NEW_T) for name, v in SPEED_ROWS]
            + [("04", "HDrp", "21.00", NEW_T), ("04", "轴承温度", "...", "—")]
            + [("05", "HDrp", "21.00", NEW_T), ("06", "", "...", "—")],
        )
        self.assertEqual([r[3] for r in rows if r[2] == "轴承温度"], ["摄氏度"])

    def test_period_with_no_readings_at_all_keeps_every_item_once(self):
        rows = self.report(form(day_from="2020/01/01", day_to="2020/01/02"))
        self.assertEqual(
            [r[:2] for r in self.seen(rows)],
            [r[:2] for r in self.seen(self.report(form()))],
        )
        self.assertEqual({r[2:] for r in self.seen(rows)}, {("...", "—")})

    def test_point_that_never_measured_the_ticked_items_keeps_one_row(self):
        rows = self.report(form(["HDm", "HDc"]))
        self.assertEqual(
            [r for r in self.seen(rows) if r[0] in ("02", "05", "06")],
            [
                ("02", "", "...", "—"),
                ("05", "", "...", "—"),
                ("06", "", "...", "—"),
            ],
        )
        self.assertEqual(len(rows), 9)

    def test_record_that_cannot_be_decoded_keeps_its_time(self):
        site = {1: [(SHOCK, NEW)], 2: [(SHOCK, NEW)]}
        src = source(site, temperature=None, broken={(2, NEW)})
        want = [("01", "HDm", "35.00", NEW_T), ("02", "HDm", "...", NEW_T)]
        self.assertEqual(self.seen(self.report(form(["HDm"]), src)), want)
        self.assertEqual(
            self.seen(
                self.report(form(["HDm"], "2024/07/20", "2024/07/25"), src)
            ),
            want,
        )
        self.assertEqual(
            self.seen(
                self.report(form(["HDm"], "2024/07/01", "2024/07/02"), src)
            ),
            [("01", "HDm", "...", "—"), ("02", "HDm", "...", "—")],
        )

    def test_alarm_summary_counts_only_values_over_the_limit(self):
        rows = self.report(form(limits='{"HDm": {"预警": 30}}'))
        self.assertEqual(len(rows), 21 + 2 + 3)
        self.assertEqual(rows[22][:2], ["报警统计", "共 3 项"])
        self.assertEqual(
            [(r[0], r[2], r[4]) for r in rows[23:]],
            [(f"A-0001-0{n}", "HDm", "35.00 " + WARN) for n in (1, 3, 4)],
        )

    def test_machine_number_without_a_device_row_is_listed_and_reported(self):
        src = source()
        src._conns["SITEDB"].execute(
            "INSERT INTO COMPREG VALUES ('   Z-0009', '水泵')"
        )
        add_point(src, 11, "    TJ", "TJ-01", [(SHOCK, NEW)])
        add_point(src, 12, "TJ", "TJ-02", [(SPEED, OLD)])
        add_point(src, 13, " D-0005", "D-0005-01", temperature=41.5)
        add_point(src, 14, " C-0004", "C-0004-01", technique="从未测过")
        add_point(src, 15, "   ", "X-01", [(SHOCK, NEW)], technique="空编号")
        add_point(src, 16, None, "X-02", [(SHOCK, NEW)], technique="没有编号")
        self.assertEqual(
            [(m.no, m.name) for m in src.list_machines("SITEDB")],
            [
                ("A-0001", "试验台"),
                ("Z-0009", "水泵"),
                ("D-0005", "无设备名"),
                ("TJ", "无设备名"),
            ],
        )
        self.assertFalse(
            {"从未测过", "空编号", "没有编号"}
            & set(src.techniques("SITEDB").values())
        )
        self.assertEqual(
            self.seen(self.report(dict(form(), machine=["TJ"]), src)),
            [("01", "HDm", "35.00", NEW_T), ("01", "HDc", "7.00", NEW_T)]
            + [("02", name, v, OLD_T) for name, v in SPEED_ROWS],
        )
        self.assertEqual(
            self.seen(self.report(dict(form(), machine=["D-0005"]), src)),
            [("01", "轴承温度", "41.50", NEW_T)],
        )
        self.assertEqual(self.report(form(), src), self.report(form()))

    def test_values_of_a_machine_without_a_device_row_can_be_ticked_when_no_machine_has_one(
        self,
    ):
        src = source(site={}, temperature=None)
        src._conns["SITEDB"].execute("DELETE FROM COMPREG")
        add_point(src, 11, "    TJ", "TJ-01", [(SHOCK, NEW)])
        self.assertEqual(
            self.seen(self.report(dict(form(["HDm"]), machine=["TJ"]), src)),
            [("01", "HDm", "35.00", NEW_T)],
        )

    def test_point_with_two_technique_rows_for_one_number_shows_each_record_once(
        self,
    ):
        src = source()
        add_point(src, 11, "    TJ", "TJ-01", [(SHOCK, OLD), (SHOCK, NEW)])
        src._conns["SITEDB"].execute("DELETE FROM MPKT_TECH WHERE MpktInt = 11")
        src._conns["SITEDB"].executemany(
            "INSERT INTO MPKT_TECH VALUES (11, ?, ?, ?)",
            [
                (decode.SHOCK + 1, 7, "10-1000 Hz"),
                (decode.SHOCK + 1, 6, "高清冲击脉冲"),
            ],
        )
        rows = self.report(
            dict(form(["HDm"], "2024/07/01", "2024/07/31"), machine=["TJ"]), src
        )
        self.assertEqual(
            sorted(self.seen(rows)),
            [("01", "HDm", "35.00", OLD_T), ("01", "HDm", "35.00", NEW_T)],
        )

    def test_period_before_the_first_new_record_shows_the_older_records(self):
        src = source({1: [(SHOCK, NEW)]}, temperature=None)
        add_old(src, 1, [(SHOCK_40, MAY), (SHOCK, OLD)])
        self.assertEqual(
            self.seen(
                self.report(form(["HDm"], "2024/05/01", "2024/05/31"), src)
            ),
            [("01", "HDm", "40.00", MAY_T)],
        )
        self.assertEqual(
            self.seen(self.report(form(["HDm"]), src)),
            [("01", "HDm", "35.00", NEW_T)],
        )

    def test_period_across_both_tables_has_every_record_once(self):
        src = source({1: [(SHOCK, OLD), (SHOCK, NEW)]}, temperature=None)
        add_old(src, 1, [(SHOCK_40, MAY), (SHOCK, OLD)])
        want = [
            ("01", "HDm", "35.00", NEW_T),
            ("01", "HDm", "35.00", OLD_T),
            ("01", "HDm", "40.00", MAY_T),
        ]
        self.assertEqual(
            self.seen(
                self.report(form(["HDm"], "2024/05/01", "2024/07/31"), src)
            ),
            want,
        )
        f = form(["HDm"], "2024/05/01", "2024/07/31")
        self.assertEqual(
            self.seen(self.report(dict(f, date_from=[""]), src)), want
        )
        self.assertEqual(
            self.seen(self.report(dict(f, date_to=[""]), src)), want
        )

    def test_period_limits_are_exact_to_the_minute(self):
        src = source({1: [(SHOCK, NEW)]}, temperature=None)
        at = [
            datetime.datetime(2024, 5, 2, 8, m, s)
            for m, s in ((29, 59), (30, 0), (45, 59), (46, 0))
        ]
        add_old(src, 1, [(SHOCK, t) for t in at])
        f = dict(
            form(["HDm"], "2024/05/02", "2024/05/02"),
            with_time=["1"],
            time_from=["08:30"],
            time_to=["08:45"],
        )
        self.assertEqual(
            [r[3] for r in self.seen(self.report(f, src))],
            ["2024-05-02 08:45", "2024-05-02 08:30"],
        )
        f = form(["HDm"], "2024/05/01", "9999/12/31")
        self.assertEqual(len(self.report(f, src)), 5)

    def test_machine_with_only_older_records_is_listed_ticked_and_reported(
        self,
    ):
        src = source()
        add_point(src, 11, "    TJ", "TJ-01", technique="振动速度")
        src._conns["SITEDB"].execute(
            "UPDATE MPKT_TECH SET AssInt = ? WHERE MpktInt = 11",
            (decode.VIBRATION + 1,),
        )
        add_old(src, 11, [(SPEED, MAY)])
        tj = src.list_machines("SITEDB")[-1]
        self.assertEqual(tj.no, "TJ")
        self.assertTrue(web.has_data(src, "SITEDB", tj))
        self.assertEqual(
            self.seen(
                self.report(dict(form(["速度 RMS"]), machine=["TJ"]), src)
            ),
            [("01", "速度 RMS", "2.00", MAY_T)],
        )

    def states(self, src):
        return {
            v["label"]: v["reason"] or "可选"
            for g in src.measurement_catalog("SITEDB")
            for v in g["values"]
        }

    def test_tick_list_counts_older_records(self):
        src = source(
            {1: [(SHOCK, NEW)], 2: [(ENVELOPE, NEW)]}, temperature=None
        )
        src._conns["SITEDB"].execute("DELETE FROM measva")
        self.assertEqual(
            self.states(src),
            {"HDm": "无记录", "HDc": "无记录", "HDrp": "无记录"},
        )
        src._cache.clear()
        add_old(src, 1, [(SHOCK, OLD)])
        self.assertEqual(
            self.states(src), {"HDm": "可选", "HDc": "可选", "HDrp": "无记录"}
        )

    def test_item_in_any_stored_record_can_be_ticked_and_one_never_recorded_stays_grey(
        self,
    ):
        no_hdc = (decode.SHOCK, SHOCK[1], {"RPM": 1494, "HDm": 35})
        only_hdm = (decode.SHOCK, SHOCK[1], {"RPM": 1494, "HDm": 36})
        for where in ("new", "old"):
            with self.subTest(where):
                src = source(
                    {1: [(no_hdc, NEW)] + [(SHOCK, OLD)] * (where == "new")},
                    temperature=None,
                )
                if where == "old":
                    add_old(src, 1, [(only_hdm, MAY), (SHOCK, OLD)])
                self.assertEqual(
                    self.states(src), {"HDm": "可选", "HDc": "可选"}
                )
                self.assertEqual(
                    self.seen(
                        self.report(
                            form(["HDc"], "2024/07/01", "2024/07/18"), src
                        )
                    ),
                    [("01", "HDc", "7.00", OLD_T)],
                )
        src = source({1: [(no_hdc, NEW)]}, temperature=None)
        add_old(src, 1, [(only_hdm, MAY), (no_hdc, OLD)])
        self.assertEqual(self.states(src), {"HDm": "可选", "HDc": "不支持"})

    def test_newest_record_that_cannot_be_read_does_not_hide_the_items(self):
        src = source(
            {1: [((decode.SHOCK, "1000 Hz", SHOCK[2]), OLD)]}, temperature=None
        )
        src._conns["SITEDB"].execute(
            "INSERT INTO measva VALUES (1, ?, ?, X'00')",
            (decode.SHOCK + 1, NEW.isoformat(" ")),
        )
        self.assertEqual(self.states(src), {"HDm": "可选", "HDc": "可选"})
        self.assertTrue(
            web.has_data(src, "SITEDB", src.list_machines("SITEDB")[0])
        )

    def test_item_first_recorded_after_the_search_can_be_ticked_within_ten_minutes(
        self,
    ):
        no_hdc = (decode.SHOCK, SHOCK[1], {"RPM": 1494, "HDm": 35})
        src = source({1: [(no_hdc, NEW)]}, temperature=None)
        now = [1000.0]
        with (
            patch.object(sql, "time", SimpleNamespace(time=lambda: now[0])),
            patch.object(src, "_run", wraps=src._run) as run,
        ):
            self.assertEqual(self.states(src)["HDc"], "不支持")
            add_old(src, 1, [(SHOCK, OLD)])
            now[0] += 30
            self.assertEqual(self.states(src)["HDc"], "不支持")
            self.assertEqual(
                [c.args[1] for c in run.call_args_list].count("older_records"),
                1,
            )
            now[0] += 600
            self.assertEqual(self.states(src)["HDc"], "可选")
            now[0] += 6000
            self.assertEqual(self.states(src)["HDc"], "可选")
            self.assertEqual(
                [c.args[1] for c in run.call_args_list].count("older_records"),
                2,
            )

    def test_database_without_the_older_table_still_opens(self):
        src = source(old_table=False)
        for f in (
            form(),
            form(day_from="2024/07/20", day_to="2024/07/25"),
            form(day_from="2020/01/01", day_to="2020/01/02"),
        ):
            src._cache.clear()
            self.assertEqual(self.report(f, src), self.report(f))
        self.assertEqual(self.states(src), self.states(source()))

    def test_quick_report_gives_the_same_rows(self):
        card = quick.clean_card(
            {
                "name": "常用",
                "db": "SITEDB",
                "m": ["A-0001"],
                "items": ITEMS,
                "period": "range",
                "from": "2024-07-20",
                "to": "2024-07-25",
            }
        )
        saved = quick.card_form(card, today=datetime.date(2024, 7, 25))
        self.assertEqual(
            self.report(dict(saved, th_all=['{"": {}}'])),
            self.report(form(day_from="2024/07/20", day_to="2024/07/25")),
        )


if __name__ == "__main__":
    unittest.main()
