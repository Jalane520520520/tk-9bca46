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
    db: str = ""


@dataclass(frozen=True)
class Reading:
    point_no: str
    point_name: str
    technique: str
    value: Optional[float]
    unit: str
    measured_at: Optional[datetime]
    outside: str = ""
    setup: str = ""

    @staticmethod
    def empty(point_no: str, point_name: str) -> "Reading":
        return Reading(point_no, point_name, "", None, "", None)


def setup_name(tech_name: Optional[str], assignment) -> str:
    return (tech_name or "").strip() or f"测量技术 {assignment}"
