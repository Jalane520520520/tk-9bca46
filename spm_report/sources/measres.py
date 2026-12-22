"""MEASRES 表里的读数：用户自定义的值（如轴承温度），和手持仪器（或手输）的 dBm、dBc。
在线测量不在这张表，在 measva。"""

from __future__ import annotations

from typing import Dict, List

from spm_report.decode import unpack_dbm_dbc
from spm_report.measurement_catalog import HANDHELD


def measres_values(queries, run, user) -> Dict[int, List[tuple]]:
    """每个测点的 (名称, 值, 单位, 时间)。run(查询名) 只查这一台设备。
    user：这台设备的测点 → 用户自定义值的 (名称, 单位)。解不了的 dBm_dBc 整行跳过，不当作测过。"""
    out: Dict[int, List[tuple]] = {}
    if user:
        for r in run("user_values"):
            point = int(r["point_id"])
            if point in user:
                label, unit = user[point]
                out.setdefault(point, []).append(
                    (label, float(r["value"]), unit, r["measured_at"])
                )
    if "handheld_values" in queries:
        for r in run("handheld_values"):
            values = unpack_dbm_dbc(r["packed"])
            for key, label, unit in HANDHELD if values else ():
                out.setdefault(int(r["point_id"]), []).append(
                    (label, float(values[key]), unit, r["measured_at"])
                )
    return out
