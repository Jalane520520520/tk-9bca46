"""One row per Measuring point and item, the same in the preview, Word, PDF and page count.

Data: the Client's real SITEDB records (tests/real_rows_support.py), read by the app's own
SqlSource; a test changes only the one value under test.
"""

import datetime
import unittest
from unittest.mock import patch

from spm_report import decode, quick, web_dbchoice, web_form, web_state
from spm_report.render_report import WARN
from tests.real_rows_support import (
    DATABASE,
    MACHINE_NO,
    SHOCK_11,
    SHOCK_107,
    SHOCK_NEW,
    SHOCK_OLD,
    SPEED_OLD,
    RowsReport,
    at,
    damaged,
    real,
    source,
)
from tests.rows_per_point_support import ITEMS, add_point, form

# The real values a Report prints, two decimals.
SHOCK_ROWS = [("HDm", "35.40"), ("HDc", "6.50")]  # SHOCK_NEW
SPEED_2_ROWS = [  # point 2, 2024-07-22 15:47
    ("位移 Rms", "1.10"),
    ("速度 RMS", "0.35"),
    ("加速度 Rms", "1.99"),
    ("速度峰值", "2.26"),
    ("速度峰峰值", "3.70"),
]
SPEED_4_ROWS = [  # point 4, 2024-07-23 09:53
    ("位移 Rms", "0.68"),
    ("速度 RMS", "0.25"),
    ("加速度 Rms", "1.58"),
    ("速度峰值", "1.23"),
    ("速度峰峰值", "2.45"),
]
SPEED_5_ROWS = [  # point 5, 2025-02-28 09:09
    ("位移 Rms", "13.68"),
    ("速度 RMS", "3.37"),
    ("加速度 Rms", "4.72"),
    ("速度峰值", "12.25"),
    ("速度峰峰值", "21.37"),
]
SPEED_OLD_ROWS = [
    ("位移 Rms", "1.14"),
    ("速度 RMS", "0.34"),
    ("加速度 Rms", "1.82"),
    ("速度峰值", "1.46"),
    ("速度峰峰值", "2.92"),
]
AT_2_SPEED, AT_2_ENVELOPE = "2024-07-22 15:47", "2024-07-22 16:30"
AT_3 = "2024-07-23 10:07"
AT_4_SPEED, AT_4_ENVELOPE = "2024-07-23 09:53", "2024-07-23 09:52"
AT_5 = "2025-02-28 09:09"
AT_TEMPERATURE = "2024-07-17 10:23"


def latest_rows():
    """What a Report of the newest value of every item lists for A-0001."""
    return (
        [("01", name, v, at(SHOCK_NEW)) for name, v in SHOCK_ROWS]
        + [("02", name, v, AT_2_SPEED) for name, v in SPEED_2_ROWS]
        + [("02", "HDrp", "21.20", AT_2_ENVELOPE)]
        + [("03", "HDrp", "35.60", AT_3)]
        + [
            ("04", "HDm", "33.80", at(SHOCK_11)),
            ("04", "HDc", "17.80", at(SHOCK_11)),
        ]
        + [("04", name, v, AT_4_SPEED) for name, v in SPEED_4_ROWS]
        + [
            ("04", "HDrp", "23.20", AT_4_ENVELOPE),
            ("04", "轴承温度", "30.90", AT_TEMPERATURE),
        ]
        + [("05", "HDm", "20.60", AT_5), ("05", "HDc", "-7.60", AT_5)]
        + [("05", name, v, AT_5) for name, v in SPEED_5_ROWS]
        + [("06", "", "...", "—")]
    )


class RowsPerPointTest(RowsReport):
    def test_latest_value_lists_only_what_each_point_has_ever_measured(self):
        rows = self.report(form())
        self.assertEqual(self.seen(rows), latest_rows())
        self.assertEqual(len(rows), 26)
        self.assertEqual(
            [r[:2] for r in rows if r[0]],
            [[f"{MACHINE_NO}-0{n}", f"测点0{n}"] for n in range(1, 7)],
        )

    def test_item_measured_before_but_not_in_the_period_keeps_one_row_with_three_dots(
        self,
    ):
        rows = self.report(form(day_from="2024/07/23", day_to="2024/07/25"))
        self.assertEqual(
            self.seen(rows),
            [
                ("01", "HDm", "35.40", at(SHOCK_NEW)),
                ("01", "HDm", "35.00", at(SHOCK_OLD)),
                ("01", "HDc", "6.50", at(SHOCK_NEW)),
                ("01", "HDc", "6.40", at(SHOCK_OLD)),
            ]
            + [("02", name, "...", "—") for name, _ in SPEED_2_ROWS]
            + [("02", "HDrp", "...", "—"), ("03", "HDrp", "35.60", AT_3)]
            + [
                ("04", "HDm", "33.80", at(SHOCK_11)),
                ("04", "HDc", "17.80", at(SHOCK_11)),
            ]
            + [("04", name, v, AT_4_SPEED) for name, v in SPEED_4_ROWS]
            + [
                ("04", "HDrp", "23.20", AT_4_ENVELOPE),
                ("04", "轴承温度", "...", "—"),
            ]
            + [("05", "HDm", "...", "—"), ("05", "HDc", "...", "—")]
            + [("05", name, "...", "—") for name, _ in SPEED_5_ROWS]
            + [("06", "", "...", "—")],
        )
        self.assertEqual([r[3] for r in rows if r[2] == "轴承温度"], ["摄氏度"])

    def test_period_with_no_readings_at_all_keeps_every_item_once(self):
        rows = self.report(form(day_from="2020/01/01", day_to="2020/01/02"))
        self.assertEqual(
            [r[:2] for r in self.seen(rows)], [r[:2] for r in latest_rows()]
        )
        self.assertEqual({r[2:] for r in self.seen(rows)}, {("...", "—")})

    def test_point_that_never_measured_the_ticked_items_keeps_one_row(self):
        rows = self.report(form(["HDm", "HDc"]))
        self.assertEqual(
            [r for r in self.seen(rows) if r[0] in ("02", "03", "06")],
            [
                ("02", "", "...", "—"),
                ("03", "", "...", "—"),
                ("06", "", "...", "—"),
            ],
        )
        self.assertEqual(len(rows), 9)

    def test_record_that_cannot_be_decoded_keeps_its_time(self):
        src = source({1: [SHOCK_NEW], 4: [damaged(SHOCK_11)]}, temperature=None)
        want = [
            ("01", "HDm", "35.40", at(SHOCK_NEW)),
            ("04", "HDm", "...", at(SHOCK_11)),
        ]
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
            [("01", "HDm", "...", "—"), ("04", "HDm", "...", "—")],
        )

    def test_alarm_summary_counts_only_values_over_the_limit(self):
        rows = self.report(form(limits='{"HDm": {"预警": 30}}'))
        self.assertEqual(len(rows), 26 + 2 + 2)
        self.assertEqual(rows[27][:2], ["报警统计", "共 2 项"])
        self.assertEqual(
            [(r[0], r[2], r[4]) for r in rows[28:]],
            [
                (f"{MACHINE_NO}-01", "HDm", "35.40 " + WARN),
                (f"{MACHINE_NO}-04", "HDm", "33.80 " + WARN),
            ],
        )

    def test_machine_number_without_a_device_row_is_listed_and_reported(self):
        src = source()
        src._conns[DATABASE].execute(
            "INSERT INTO COMPREG VALUES ('   Z-0009', '水泵')"
        )
        add_point(src, 11, "    TJ", "TJ-01", [real(SHOCK_NEW)])
        add_point(src, 12, "TJ", "TJ-02", [real(SPEED_OLD)])
        add_point(
            src,
            13,
            " D-0005",
            "D-0005-01",
            temperature=("2024-07-23 09:53:00", 41.5),
        )
        add_point(src, 14, " C-0004", "C-0004-01", technique="从未测过")
        add_point(src, 15, "   ", "X-01", [real(SHOCK_NEW)], "空编号")
        add_point(src, 16, None, "X-02", [real(SHOCK_NEW)], "没有编号")
        self.assertEqual(
            [(m.no, m.name) for m in src.list_machines(DATABASE)],
            [
                (MACHINE_NO, "试验台"),
                ("Z-0009", "水泵"),
                ("D-0005", "无设备名"),
                ("TJ", "无设备名"),
            ],
        )
        self.assertFalse(
            {"从未测过", "空编号", "没有编号"}
            & set(src.techniques(DATABASE).values())
        )
        self.assertEqual(
            self.seen(self.report(dict(form(), machine=["TJ"]), src)),
            [("01", name, v, at(SHOCK_NEW)) for name, v in SHOCK_ROWS]
            + [("02", name, v, at(SPEED_OLD)) for name, v in SPEED_OLD_ROWS],
        )
        self.assertEqual(
            self.seen(self.report(dict(form(), machine=["D-0005"]), src)),
            [("01", "轴承温度", "41.50", "2024-07-23 09:53")],
        )
        self.assertEqual(self.report(form(), src), self.report(form()))

    def test_values_of_a_machine_without_a_device_row_can_be_ticked_when_no_machine_has_one(
        self,
    ):
        src = source(site={}, temperature=None)
        src._conns[DATABASE].execute("DELETE FROM COMPREG")
        add_point(src, 11, "    TJ", "TJ-01", [real(SHOCK_NEW)])
        self.assertEqual(
            self.seen(self.report(dict(form(["HDm"]), machine=["TJ"]), src)),
            [("01", "HDm", "35.40", at(SHOCK_NEW))],
        )

    def test_point_with_two_technique_rows_for_one_number_shows_each_record_once(
        self,
    ):
        src = source()
        add_point(
            src, 11, "    TJ", "TJ-01", [real(SHOCK_OLD), real(SHOCK_NEW)]
        )
        assignment = decode.parse_record(real(SHOCK_NEW)).assignment
        src._conns[DATABASE].execute("DELETE FROM MPKT_TECH WHERE MpktInt = 11")
        src._conns[DATABASE].executemany(
            "INSERT INTO MPKT_TECH VALUES (11, ?, ?, ?)",
            [(assignment, 7, "10-1000 Hz"), (assignment, 6, "高清冲击脉冲")],
        )
        rows = self.report(
            dict(form(["HDm"], "2024/07/01", "2024/07/31"), machine=["TJ"]), src
        )
        self.assertEqual(
            sorted(self.seen(rows)),
            [
                ("01", "HDm", "35.00", at(SHOCK_OLD)),
                ("01", "HDm", "35.40", at(SHOCK_NEW)),
            ],
        )

    def test_newest_record_that_cannot_be_read_does_not_hide_the_items(self):
        """SHOCK_107's setup is named 100 阶次, 800 线数: the name does not say 冲击脉冲."""
        src = source({1: [SHOCK_107]}, temperature=None)
        src._conns[DATABASE].execute(
            "INSERT INTO measva VALUES (1, ?, ?, X'00')",
            (
                decode.parse_record(real(SHOCK_107)).assignment,
                "2025-02-28 09:10:00",
            ),
        )
        self.assertEqual(self.states(src), {"HDm": "可选", "HDc": "可选"})
        self.assertTrue(
            web_dbchoice.has_data(src, DATABASE, src.list_machines(DATABASE)[0])
        )

    def test_quick_report_gives_the_same_rows(self):
        card = quick.clean_card(
            {
                "name": "常用",
                "db": DATABASE,
                "m": [MACHINE_NO],
                "items": ITEMS,
                "period": "range",
                "from": "2024-07-20",
                "to": "2024-07-25",
            }
        )
        request = quick.card_request(card, today=datetime.date(2024, 7, 25))
        with patch.dict(web_state.STATE, {"source": source()}):
            from_card, _ = web_form.selection({"th_all": ['{"": {}}']}, request)
            from_page, _ = web_form.selection(
                dict(form(day_from="2024/07/20", day_to="2024/07/25"))
            )
        self.assertEqual(from_card.devices, from_page.devices)


if __name__ == "__main__":
    unittest.main()
