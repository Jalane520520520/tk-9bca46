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


@dataclass(frozen=True)
class Reading:
    point_no: str
    point_name: str
    technique: str
    value: Optional[float]
    unit: str
    measured_at: Optional[datetime]
    outside: str = ""  # 测过这一项，但不在所选时间段
