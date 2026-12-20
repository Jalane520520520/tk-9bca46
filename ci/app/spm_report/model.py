from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Optional


@dataclass(frozen=True)
class Machine:
    id: str
    no: str
    name: str
    group: str = ""
    db: str = ""  # 设备所在的数据库；限值和测点图按它分开


@dataclass(frozen=True)
class Reading:
    point_no: str
    point_name: str
    technique: str
    value: Optional[float]
    unit: str
    measured_at: Optional[datetime]
    outside: str = ""  # 测过这一项，但不在所选时间段
    setup: str = ""  # 测量设置的名称；同一个测点上两个设置测同一项时，靠它分开

    @staticmethod
    def empty(point_no: str, point_name: str) -> "Reading":
        """A point that has no reading at all: it still shows in the report."""
        return Reading(point_no, point_name, "", None, "", None)


def setup_name(tech_name: Optional[str], assignment) -> str:
    """The name of a measuring setup: its technique name, or its number when the
    record carries none."""
    return (tech_name or "").strip() or f"测量技术 {assignment}"
