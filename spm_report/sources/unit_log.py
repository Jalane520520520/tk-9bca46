"""采集单元（CES）日志里的 dBm、dBc。

在线测量的记录（measva 的 SymCache）里没有这两个值，单元的日志里有：一行一个结果，写着测点编号、时间、HDM、HDC、DBM、DBC。
（手持仪器测的 dBm、dBc 在数据库的 MEASRES.dBm_dBc 里，由 measres.py 读，和这里无关。）
日志不写是哪个数据库，所以只有测点、时间（到秒）、HDm、HDc 全对上的那一条记录才补；
对不上的一律不用，免得把别的数据库的数写到这个测点上（12-16 现场：721 个结果只有 6 个对得上）。
"""

from __future__ import annotations

import datetime
import glob
import json
import re
import time
from pathlib import Path
from typing import Callable, Dict, List, NamedTuple, Optional, Tuple

from spm_report.measurement_catalog import read_record

CHINA = datetime.timedelta(hours=8)  # 日志是 UTC，数据库是北京时间
ROUNDING = 0.051  # 日志和数据库的 HDm、HDc 都只留一位小数
SEARCH_AGAIN_SECONDS = 600
FIELDS = [("dBm", "dBm", ""), ("dBc", "dBc", "")]
VALUE = re.compile(r"^(HDM|HDC|DBM|DBC|ECODE)=(\S+)\s*$", re.M)
POINT = re.compile(r"\\(\d+)_\d+_\d+\\$")


class Result(NamedTuple):
    point_id: int
    second: datetime.datetime
    hdm: float
    hdc: float
    dbm: float
    dbc: float


def read_line(line: str) -> Optional[Result]:
    """读不懂的行、出错的结果（ECODE 不是 0）返回空。"""
    if "DBM=" not in line:
        return None
    try:
        row = json.loads(line)
        got = dict(VALUE.findall(row["message"]))
        point = POINT.search(row["logger"])
        if point is None or int(got["ECODE"]) != 0:
            return None
        utc = datetime.datetime.strptime(row["date"][:19], "%Y-%m-%dT%H:%M:%S")
        return Result(
            int(point[1]),
            utc + CHINA,
            *(float(got[name]) for name in ("HDM", "HDC", "DBM", "DBC")),
        )
    except (ValueError, KeyError, TypeError):
        return None


class UnitLog:
    def __init__(self, folders: List[str]):
        self.folders = folders
        self._files: Dict[str, Tuple[tuple, List[Result]]] = {}
        self._searched: Dict[str, Tuple[float, set]] = {}

    def results(self) -> List[Result]:
        """没变过的文件不重读；日志文件写满会被单元删掉，读不到就跳过。"""
        files = {}
        for folder in self.folders:
            for path in sorted(glob.glob(str(Path(folder) / "CU_*.json"))):
                try:
                    files[path] = self._read_file(path)
                except OSError:
                    continue
        self._files = files
        return [r for _, found in files.values() for r in found]

    def _read_file(self, path: str) -> Tuple[tuple, List[Result]]:
        stat = Path(path).stat()
        stamp = (stat.st_mtime_ns, stat.st_size)
        old = self._files.get(path)
        if old and old[0] == stamp:
            return old
        with open(path, encoding="utf-8", errors="replace") as f:
            return stamp, [r for r in map(read_line, f) if r]

    def index(self) -> Dict[tuple, List[Result]]:
        out: Dict[tuple, List[Result]] = {}
        for r in self.results():
            out.setdefault((r.point_id, r.second), []).append(r)
        return out

    def techniques(self, database: str, run: Callable[..., List[dict]]) -> set:
        """这个库里哪几项技术有对得上的记录。没有的话，过一阵再找。"""
        searched, found = self._searched.get(database, (0, set()))
        if not found and time.time() - searched >= SEARCH_AGAIN_SECONDS:  # noqa: TID251
            found = self._search(database, run)
            self._searched[database] = (time.time(), found)  # noqa: TID251
        return found

    def _search(self, database: str, run: Callable[..., List[dict]]) -> set:
        """从最近一天往前找，找到就停。"""
        index = self.index()
        for day in sorted({second.date() for _, second in index}, reverse=True):
            start = datetime.datetime.combine(day, datetime.time())
            limits = (start, start + datetime.timedelta(days=1))
            found = {
                (int(r["assignment"]), str(r["tech_name"] or "").strip())
                for r in run(database, "records_on_day", limits)
                if "dBm" in with_logged(index, r)[1]
            }
            if found:
                return found
        return set()


def with_logged(index: Dict[tuple, List[Result]], record: dict):
    """一条记录的项目和数值；日志里有对得上的结果，再加上 dBm、dBc。"""
    fields, values = read_record(
        record["symcache"], str(record.get("tech_name") or "")
    )
    key = (int(record["point_id"]), record["measured_at"])
    more = values_for(index, key, values)
    return (fields + FIELDS, {**values, **more}) if more else (fields, values)


def add_to_catalog(catalog: List[dict], techniques: set) -> None:
    """有对得上的记录，dBm、dBc 才可以勾。"""
    for group in catalog:
        if (group["assignment"], group["name"]) in techniques:
            group["values"] += [
                {
                    "key": key,
                    "label": label,
                    "unit": unit,
                    "supported": True,
                    "short": label,
                    "reason": "",
                }
                for key, label, unit in FIELDS
            ]


def values_for(
    index: Dict[tuple, List[Result]], key: tuple, values: Dict[str, float]
) -> Dict[str, float]:
    """key：测点编号、数据库里的时间。"""
    point_id, at = key
    if not index or at is None or not {"HDm", "HDc"} <= set(values):
        return {}
    for r in index.get((point_id, at.replace(microsecond=0)), []):
        if (
            abs(r.hdm - values["HDm"]) < ROUNDING
            and abs(r.hdc - values["HDc"]) < ROUNDING
        ):
            return {"dBm": r.dbm, "dBc": r.dbc}
    return {}
