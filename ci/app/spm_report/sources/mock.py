from __future__ import annotations

from datetime import datetime
from typing import Dict, List

from spm_report.model import Machine, Reading

_MACHINES = {
    "CNTV": [
        Machine("m1", "A-0002", "2#回转齿轮箱"),
        Machine("m2", "H2-HD23", "EVA挤出机减速箱"),
    ],
    "BONM": [
        Machine("m3", "YM-7001", "1#引风机"),
    ],
}


def _hist(no, name, tech, unit, latest, older):  # noqa: PLR0913
    t1, v1 = latest
    rows = [Reading(no, name, tech, v1, unit, t1)]
    for t, v in older:
        rows.append(Reading(no, name, tech, v, unit, t))
    return rows


_T = datetime(2026, 9, 22, 8, 42, 8)
_OLD = datetime(2026, 6, 9, 16, 54, 4)

_READINGS: Dict[str, List[Reading]] = {
    "m3": (
        _hist(
            "YM-7001-01",
            "电机驱动端",
            "振动速度_水平",
            "mm/s",
            (_T, 2.46),
            [(_OLD, 2.31)],
        )
        + _hist(
            "YM-7001-01", "电机驱动端", "HDm", "HDn", (_T, 24), [(_OLD, 21)]
        )
    ),
    "m1": (
        _hist(
            "A-0002-01",
            "电机非驱动端",
            "振动速度_水平",
            "mm/s",
            (_T, 3.38),
            [(_OLD, 2.95)],
        )
        + _hist(
            "A-0002-01", "电机非驱动端", "HDm", "HDn", (_T, 37), [(_OLD, 31)]
        )
        + _hist(
            "A-0002-02",
            "电机驱动端",
            "振动速度_水平",
            "mm/s",
            (_T, 2.10),
            [(_OLD, 2.02)],
        )
        + _hist("A-0002-02", "电机驱动端", "HDm", "HDn", (_T, 19), [(_OLD, 18)])
        + _hist(
            "A-0002-04",
            "减速机输入远电机端",
            "振动速度_水平",
            "mm/s",
            (_T, 1.87),
            [],
        )
        + _hist("A-0002-04", "减速机输入远电机端", "HDm", "HDn", (_T, 16), [])
        + _hist(
            "A-0002-07",
            "减速机输出轴近电机端",
            "振动速度_水平",
            "mm/s",
            (_T, 4.62),
            [(_OLD, 3.90)],
        )
        + _hist(
            "A-0002-07",
            "减速机输出轴近电机端",
            "HDm",
            "HDn",
            (_T, 33),
            [(_OLD, 25)],
        )
        + _hist(
            "A-0002-08",
            "减速机输出轴远电机端",
            "振动速度_水平",
            "mm/s",
            (_T, 5.15),
            [(_OLD, 4.10)],
        )
        + _hist(
            "A-0002-08",
            "减速机输出轴远电机端",
            "HDm",
            "HDn",
            (_T, 38),
            [(_OLD, 29)],
        )
    ),
    "m2": (
        _hist(
            "H2-HD23-01",
            "高速轴输入",
            "HDm",
            "dB",
            (_T, -2),
            [
                (datetime(2026, 9, 22, 8, 41, 57), -5),
                (datetime(2026, 9, 22, 8, 41, 17), -12),
            ],
        )
        + _hist(
            "H2-HD23-01",
            "高速轴输入",
            "HDc",
            "dB",
            (_T, -24),
            [
                (datetime(2026, 9, 22, 8, 41, 57), -24),
                (datetime(2026, 9, 22, 8, 41, 17), -19),
            ],
        )
    ),
}

_FILL = (
    ("HDm", "HDn", 28),
    ("HDc", "HDn", 12),
    ("速度 RMS", "mm/sec", 2.6),
    ("HDrp", "dB", 9),
)
for _rows in _READINGS.values():
    _have = {(r.point_no, r.technique) for r in _rows}
    _rows.extend(
        [
            Reading(
                r.point_no,
                r.point_name,
                "速度 RMS",
                r.value,
                "mm/sec",
                r.measured_at,
            )
            for r in _rows
            if r.technique == "振动速度_水平"
        ]
    )
    _have |= {(r.point_no, r.technique) for r in _rows}
    for _i, (_no, _name) in enumerate(
        dict((r.point_no, r.point_name) for r in _rows).items()
    ):
        for _tech, _unit, _v in _FILL:
            if (_no, _tech) not in _have:
                _rows.append(
                    Reading(
                        _no, _name, _tech, round(_v + _i * 0.7, 2), _unit, _T
                    )
                )


class MockSource:
    is_mock = True

    def measurement_catalog(self, database: str):
        from spm_report.measurement_catalog import VERIFIED

        names = {1: "HDm/HDc", 2: "振动速度", 4: "高清包络值"}
        present = {
            r.technique
            for m in self.list_machines(database)
            for r in self.readings(database, m)
        }
        return [
            {
                "assignment": a,
                "name": names[a],
                "values": [
                    {
                        "key": key,
                        "label": label,
                        "unit": unit,
                        "supported": True,
                        "reason": "",
                    }
                    for key, label, unit in fields
                    if label in present
                ],
                "reason": "",
            }
            for a, fields in VERIFIED.items()
            if any(label in present for _, label, _ in fields)
        ]

    def list_databases(self) -> List[str]:
        return list(_MACHINES)

    def list_machines(self, database: str) -> List[Machine]:
        return list(_MACHINES.get(database, []))

    def readings(self, database: str, machine: Machine) -> List[Reading]:
        return list(_READINGS.get(machine.id, []))

    def close(self) -> None:
        pass
