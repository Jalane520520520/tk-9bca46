"""The read-only guard and the query file reader of the SQL source (moved out of
sql.py unchanged; sql.py re-exports every name)."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Dict, List, Optional

from spm_report.config import ROOT

QUERIES_PATH = ROOT / "queries.sql"
_FORBIDDEN = re.compile(
    r"\b(INSERT|UPDATE|DELETE|MERGE|ALTER|DROP|CREATE|EXEC|EXECUTE|TRUNCATE|GRANT|REVOKE|DENY|"
    r"BACKUP|RESTORE|DBCC|SHUTDOWN|KILL|INTO|OPENROWSET|OPENQUERY|SP_\w+|XP_\w+)\b",
    re.IGNORECASE,
)


class ReadOnlyViolation(ValueError):
    pass


def _strip_comments(sql: str) -> str:
    sql = re.sub(r"/\*.*?\*/", " ", sql, flags=re.S)
    sql = re.sub(r"--[^\n]*", " ", sql)
    sql = re.sub(r"'(?:[^']|'')*'", "''", sql)
    return sql.strip()


def check_read_only(sql: str) -> str:
    body = _strip_comments(sql).rstrip(";").strip()
    if not body:
        raise ReadOnlyViolation("查询是空的")
    if ";" in body:
        raise ReadOnlyViolation("一次只能有一条语句")
    if not re.match(r"^(SELECT|WITH)\b", body, re.IGNORECASE):
        raise ReadOnlyViolation("只允许 SELECT / WITH 查询")
    m = _FORBIDDEN.search(body)
    if m:
        raise ReadOnlyViolation(f"查询里有不允许的关键字：{m.group(0)}")
    return sql


def parse_queries(text: str) -> Dict[str, str]:
    out: Dict[str, str] = {}
    name: Optional[str] = None
    buf: List[str] = []
    for line in text.splitlines():
        m = re.match(r"^\s*--\s*name:\s*(\w+)\s*$", line)
        if m:
            if name:
                out[name] = "\n".join(buf).strip()
            name, buf = m.group(1), []
        elif name:
            buf.append(line)
    if name:
        out[name] = "\n".join(buf).strip()
    return out


def load_queries(path: Path = QUERIES_PATH) -> Dict[str, str]:
    with open(path, encoding="utf-8-sig") as f:
        return parse_queries(f.read())
