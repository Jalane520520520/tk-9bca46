"""dBm 和 dBc 来自采集单元（CES）的日志；日志一行的样子照现场 12-16 看到的原样。"""

import datetime
import json
import tempfile
import unittest
from pathlib import Path

from spm_report import decode
from spm_report.config import Settings
from spm_report.measurement_catalog import display_groups
from spm_report.model import Machine
from spm_report.sources.sql import SqlSource
from tests.records import record

PAIRED_UTC = datetime.datetime(2026, 8, 26, 3, 3, 42)
PAIRED_LOCAL = datetime.datetime(2026, 8, 26, 11, 3, 42)
LATER_UTC = datetime.datetime(2026, 12, 13, 2, 0, 0)
MACHINE = Machine("M", "M", "机组")


def line(when, values, point=9, error=0):
    """values：HDM、HDC、DBM、DBC。"""
    hdm, hdc, dbm, dbc = values
    message = (
        "DSP 1 Result Parsed: \n[GEN]\nRPM=340.000000\nSF=1450.67\n\n"
        "[DSP_CH1]\nOVERRANGE=0\nBIAS=12.351710\n"
        f"HDM={hdm}\nHDC={hdc}\nHDI=8.9\nDBM={dbm}\nDBC={dbc}\nDBI=8.93\n"
        "LUB_DAM=0.001794\nPK=6.222605\n\n"
        f"[STATUS]\nTID=1\nID=4227\nECODE={error}\n\n[TIMESTAMPS]\nt_now=1\n"
    )
    return json.dumps(
        {
            "date": when.strftime("%Y-%m-%dT%H:%M:%S.844Z"),
            "logger": f"\\MM\\MeasuringManager\\M\\Exec\\{point}_6_1\\",
            "message": message,
        }
    )


PAIRED = line(PAIRED_UTC, (0.5, -22.7, 36.38, -22.71))
LATER = line(LATER_UTC, (1.5, -20.1, 30.25, -20.13))


class UnitLogTest(unittest.TestCase):
    def source(self, *lines):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        Path(folder.name, "CU_2432C11-1.json").write_text(
            "\n".join(lines) + "\n", encoding="utf-8"
        )
        src = SqlSource(Settings(unit_logs=[folder.name]))
        row = {
            "point_id": 9,
            "assignment": 1,
            "tech_name": "SPM HD",
            "measured_at": PAIRED_LOCAL,
            "symcache": record(
                decode.SHOCK,
                "SPM HD",
                {"RPM": 340, "HDm": 0.5, "HDc": -22.7},
                point=9,
            ),
        }

        def run(_db, name, params=(), _enough=None):
            if name == "points":
                return [{"point_id": 9, "point_no": "P9", "point_name": "轴承"}]
            if name == "techniques":
                return [{"assignment": 1, "tech_name": "SPM HD"}]
            if name in {
                "user_techniques",
                "older_records",
                "handheld_values",
                "handheld_catalog",
            }:
                return []
            if name in {"measurements_between", "records_on_day"}:
                start, end = params[-2:]
                return [row] if start <= PAIRED_LOCAL < end else []
            return [row]

        src._run = run
        return src

    def values(self, rows, label):
        return [(r.value, r.measured_at) for r in rows if r.technique == label]

    def test_reading_gets_dbm_and_dbc_of_the_same_second(self):
        rows = self.source(PAIRED).readings("site", MACHINE)
        self.assertEqual(self.values(rows, "HDm"), [(0.5, PAIRED_LOCAL)])
        self.assertEqual(self.values(rows, "dBm"), [(36.38, PAIRED_LOCAL)])
        self.assertEqual(self.values(rows, "dBc"), [(-22.71, PAIRED_LOCAL)])
        self.assertEqual({r.setup for r in rows}, {"SPM HD"})

    def test_result_without_its_own_record_is_never_used(self):
        """FSTG 12-02 以后没有记录，单元还在测：那些结果是哪个库的不知道。"""
        src = self.source(PAIRED, LATER)
        for rows in (
            src.readings("site", MACHINE),
            src.readings_in("site", MACHINE),
            src.readings_in("site", MACHINE, datetime.datetime(2026, 8, 1)),
        ):
            self.assertEqual(self.values(rows, "dBm"), [(36.38, PAIRED_LOCAL)])

    def test_unit_of_another_database_is_not_used(self):
        rows = self.source(LATER).readings("site", MACHINE)
        self.assertEqual(self.values(rows, "dBm"), [])
        other = line(PAIRED_UTC, (0.9, -22.7, 36.38, -22.71))
        rows = self.source(other).readings("site", MACHINE)
        self.assertEqual(self.values(rows, "dBm"), [])

    def test_failed_result_and_broken_line_are_skipped(self):
        bad = line(LATER_UTC, (1.5, -20.1, 30.25, -20.13), error=5)
        rows = self.source(PAIRED, bad, '{"date": DBM=').readings(
            "site", MACHINE
        )
        self.assertEqual(self.values(rows, "dBm"), [(36.38, PAIRED_LOCAL)])

    def test_dbm_and_dbc_can_be_ticked_and_lr_hr_cannot(self):
        for lines, have in (((PAIRED, LATER), True), ((LATER,), False)):
            src = self.source(*lines)
            groups = display_groups(src.measurement_catalog("site"))
            shock = next(g for g in groups if g["name"] == "冲击脉冲")
            ticks = {v["label"]: v["supported"] for v in shock["values"]}
            expected = {"HDm": True, "HDc": True, "LR": False, "HR": False}
            self.assertEqual(ticks, {**expected, "dBm": have, "dBc": have})

    def test_no_log_folder_changes_nothing(self):
        src = self.source(PAIRED)
        src.unit_log.folders = ["/没有这个文件夹"]
        rows = src.readings("site", MACHINE)
        self.assertEqual({r.technique for r in rows}, {"HDm", "HDc"})


if __name__ == "__main__":
    unittest.main()
