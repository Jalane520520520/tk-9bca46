from __future__ import annotations

import csv
from collections import Counter
from datetime import datetime
from pathlib import Path
from typing import Dict, List

from spm_report.config import ROOT
from spm_report.measurement_catalog import VERIFIED, build_catalog, read_record
from spm_report.model import Machine, Reading

NOTES = ROOT / "notes"
csv.field_size_limit(10**9)

WANTED = VERIFIED


def clean_no(s: str) -> str:
    return "".join(s.split())


def _rows(name: str) -> List[dict]:
    with open(NOTES / name, encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def _parse_time(s: str) -> datetime:
    return datetime.strptime(s.strip(), "%d/%m/%Y %H:%M:%S")


class CsvSource:
    is_mock = False
    label = "演示数据源：10/8 导出的 BONM 真实数据"

    def __init__(self, notes: Path = NOTES):  # noqa: V107 (argument is ignored, the folder is read from NOTES)
        self.points = {r["MpIntno"]: r for r in _rows("测点表.csv")}
        self.comps = {
            r["CompNumber"]: r["CompName"] for r in _rows("设备表.csv")
        }
        self.meas = _rows("所有测点最近两条data.csv")
        self.tech = _rows("测量技术表.csv")
        history = NOTES / "无标题.csv"
        if history.exists():
            seen = {
                (r["MpktInt"], r["AssignmentInt"], r["DateTime"])
                for r in self.meas
            }
            for r in _rows("无标题.csv"):
                key = (r["MpktInt"], r["AssignmentInt"], r["DateTime"])
                if key not in seen:
                    seen.add(key)
                    self.meas.append(r)

    def list_databases(self) -> List[str]:
        return ["BONM"]

    def techniques(self, database: str) -> Dict[int, str]:
        seen: Dict[int, Counter] = {}
        for r in self.tech:
            seen.setdefault(int(r["AssInt"]), Counter())[
                r["TechName"].strip()
            ] += 1
        return {a: c.most_common(1)[0][0] for a, c in sorted(seen.items())}

    def measurement_catalog(self, database: str):
        return build_catalog(
            [
                {"assignment": r["AssInt"], "tech_name": r["TechName"]}
                for r in self.tech
            ],
            [
                {
                    "assignment": r["AssignmentInt"],
                    "tech_name": r.get("TechName", ""),
                    "symcache": r.get("symcache_hex", ""),
                }
                for r in self.meas
            ],
        )

    def list_machines(self, database: str) -> List[Machine]:
        out = []
        for no, name in self.comps.items():
            out.append(Machine(no, no, name))
        return out

    def readings(self, database: str, machine: Machine) -> List[Reading]:
        rows: List[Reading] = []
        names = self.techniques(
            database
        )  # 导出里有的行没有 TechName，同一个设置要用同一个名字
        for mp in self.points.values():
            if clean_no(mp["MpCompno"]) != machine.no:
                continue
            got = False
            for r in self.meas:
                if r["MpktInt"] != mp["MpIntno"]:
                    continue
                fields, vals = read_record(
                    r["symcache_hex"], r.get("TechName", "")
                )
                setup = (
                    names.get(int(r["AssignmentInt"]))
                    or f"测量技术 {r['AssignmentInt']}"
                )
                for key, label, unit in fields:
                    rows.append(
                        Reading(
                            clean_no(mp["MpNumber"]),
                            mp["MpName"],
                            label,
                            vals.get(key),
                            unit,
                            _parse_time(r["DateTime"]),
                            setup=setup,
                        )
                    )
                    got = True
            if not got:
                rows.append(
                    Reading(
                        clean_no(mp["MpNumber"]),
                        mp["MpName"],
                        "",
                        None,
                        "",
                        None,
                    )
                )
        return rows

    def close(self) -> None:
        pass
