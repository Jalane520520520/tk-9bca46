import unittest

from spm_report.decode import SHOCK
from tests.records import record
from tools.site_replay import replay

HD = record(SHOCK, "HDm/HDc", {"RPM": 1493.7, "HDm": 35.0, "HDc": 20.0}).hex()


def _report(tech_name, symcache=HD, records=5):
    return {
        "funnel": [
            {"assignment": 1, "tech_name": tech_name, "records": records}
        ],
        "samples": [
            {"assignment": 1, "tech_name": tech_name, "symcache": symcache}
        ]
        if symcache
        else [],
    }


class ReplayTest(unittest.TestCase):
    def test_known_name_and_record_is_readable(self):
        self.assertEqual(
            replay(_report("冲击脉冲 HDm/HDc"))[0]["result"], "readable"
        )

    def test_name_the_app_does_not_know(self):
        self.assertEqual(
            replay(_report("现场起的名字"))[0]["result"], "readable"
        )
        row = replay(_report("现场起的名字", symcache=""))[0]
        self.assertEqual(
            row["result"], "dropped: technique name not recognised"
        )
        self.assertEqual(row["records"], 5)

    def test_record_layout_differs(self):
        row = replay(_report("冲击脉冲 HDm/HDc", symcache="00" * 300))[0]
        self.assertEqual(row["result"], "dropped: record does not decode")

    def test_no_sample_taken(self):
        self.assertEqual(
            replay(_report("冲击脉冲 HDm/HDc", symcache=""))[0]["result"],
            "record not sampled",
        )


if __name__ == "__main__":
    unittest.main()
