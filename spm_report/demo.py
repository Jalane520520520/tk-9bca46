from __future__ import annotations

import datetime
from pathlib import Path
from typing import List, Optional, Tuple

from spm_report import clock
from spm_report.config import load_report
from spm_report.model import Machine, Reading
from spm_report.render_report import ReportOptions, build_report

DEMO_ITEMS = ["HDm", "HDc", "速度 RMS", "HDrp"]
DEMO_LIMITS = {"速度 RMS": {"正常": 2.8, "预警": 4.5, "停机": 7.1}}
DEMO_TITLE = "演示报告（测试文字，非真实数据）"
_VALUES = {
    "A": [
        (12, 8, 1.62, 18),
        (15, 9, 4.80, 21),
        (11, 7, 2.15, 17),
        (14, 10, 5.20, 24),
    ],
    "B": [(10, 6, 1.10, 15), (13, 8, 6.30, 20), None, (12, 9, 2.40, 19)],
    "C": [
        (9, 5, 0.95, 14),
        (11, 7, 1.88, 16),
        (16, 11, 2.60, 22),
        (10, 6, 1.40, 15),
    ],
}


def demo_devices(now: datetime.datetime) -> List[Tuple[Machine, List[Reading]]]:
    t = now.replace(second=0, microsecond=0) - datetime.timedelta(hours=2)
    out = []
    for k, rows in _VALUES.items():
        m = Machine(f"demo-{k}", f"测试设备{k}", f"测试文字行 {k}")
        rd: List[Reading] = []
        for i, vals in enumerate(rows, 1):
            no, name = f"TEST-{k}-0{i}", f"测试测点{i}"
            if vals is None:
                rd.append(Reading(no, name, "", None, "", None))
                continue
            for (label, unit), v in zip(
                (
                    ("HDm", "HDn"),
                    ("HDc", "HDn"),
                    ("速度 RMS", "mm/sec"),
                    ("HDrp", "dB"),
                ),
                vals,
            ):
                rd.append(Reading(no, name, label, float(v), unit, t))
        out.append((m, rd))
    return out


def build_demo(out_path: Path, now: Optional[datetime.datetime] = None) -> Path:
    now = now or clock.now()
    return build_report(
        demo_devices(now),
        load_report(),
        out_path,
        now=now,
        options=ReportOptions(
            items=DEMO_ITEMS, title=DEMO_TITLE, thresholds=DEMO_LIMITS
        ),
    )
