from __future__ import annotations

import datetime
from pathlib import Path
from typing import List, Optional, Tuple

from spm_report.config import load_report
from spm_report.measurement_catalog import DEFAULT_ITEMS, alarm_items
from spm_report.model import Machine, Reading
from spm_report.page_plan import Selection
from spm_report.render_report import build_report

DEMO_ITEMS = (
    DEFAULT_ITEMS  # HDm, HDc, 速度 RMS, HDrp: one value each in _VALUES
)
UNITS = {i.label: i.unit for i in alarm_items()}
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
            for label, v in zip(DEMO_ITEMS, vals):
                rd.append(Reading(no, name, label, float(v), UNITS[label], t))
        out.append((m, rd))
    return out


def build_demo(out_path: Path, now: Optional[datetime.datetime] = None) -> Path:
    now = now or datetime.datetime.now()  # noqa: TID251
    sel = Selection(demo_devices(now), DEMO_ITEMS, 2, False, DEMO_LIMITS)
    return build_report(sel, load_report(), out_path, now=now, title=DEMO_TITLE)
