"""The Database a test reads (spec, Testing Decisions, seam 1; ticket 34).

open_database() gives the Client's real Condmaster Database on the factory
server DESKTOP-EJ87NUK, read only, over the channel
(Mac -> Aliyun -> Guangzhou server -> tunnel -> factory server -> SQL Server).
When the factory server cannot be reached it gives the real Database copy on
this computer instead (tests/fixtures). SPM_TEST_DATABASE=local forces the copy.
Every run prints which of the two it used.

Read only, three ways, shown in the run: every query passes the app's own
check_read_only on this Mac; the connection says ApplicationIntent=ReadOnly;
the query runs inside a transaction that is always rolled back. The login is
Windows authentication on the factory server itself: no password anywhere.
"""

from __future__ import annotations

import base64
import datetime
import gzip
import json
import os
import re
import subprocess
import sys
import zlib
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Tuple

from spm_report.sources.sql_queries import check_read_only

GALAXY = Path(__file__).resolve().parents[3]
CHANNEL = GALAXY / "tools" / "channel" / "channel.py"
MACHINE = "SPM-server"
FIXTURES = Path(__file__).parent / "fixtures"
SITEDB = FIXTURES / "sitedb_samples_2026-12-14"
FORCE = "SPM_TEST_DATABASE"
Key = Tuple[str, str]

PS = r"""$ProgressPreference="SilentlyContinue"
$q=[Text.Encoding]::UTF8.GetString([Convert]::FromBase64String('__Q__'))|ConvertFrom-Json
$c=New-Object System.Data.SqlClient.SqlConnection ("Server=.\SQLEXPRESS;Database="+$q.db+";Integrated Security=True;ApplicationIntent=ReadOnly;Connect Timeout=10;Application Name=spm_tests_read_only")
$c.Open(); $x=$c.BeginTransaction(); $o=New-Object Text.StringBuilder; $T=[string][char]9; $r=$null; $who=""
$IC=[Globalization.CultureInfo]::InvariantCulture
try{ $k=$c.CreateCommand(); $k.Transaction=$x; $k.CommandTimeout=60
 $k.CommandText="SELECT SYSTEM_USER"; $who=$k.ExecuteScalar(); $k.CommandText=$q.sql; $i=0
 foreach($p in $q.params){ $v=$p[1]; if($p[0] -eq 'i'){$v=[int64]$v} elseif($p[0] -eq 'd'){$v=[datetime]::Parse($v,$IC)}
  [void]$k.Parameters.AddWithValue("@p$i",$v); $i++ }
 $r=$k.ExecuteReader(); $h=@(); for($j=0;$j -lt $r.FieldCount;$j++){$h+=$r.GetName($j)}
 [void]$o.AppendLine("H$T"+($h -join $T))
 while($r.Read()){ $e=@(); for($j=0;$j -lt $r.FieldCount;$j++){ $v=$r.GetValue($j)
  if($v -is [DBNull]){$e+='n'} elseif($v -is [byte[]]){$e+='b'+[BitConverter]::ToString($v).Replace('-','')}
  elseif($v -is [datetime]){$e+='d'+$v.ToString('yyyy-MM-ddTHH:mm:ss.ffffff')}
  elseif($v -is [string]){$e+='s'+[Convert]::ToBase64String([Text.Encoding]::UTF8.GetBytes($v))}
  else{$e+='f'+[Convert]::ToString($v,$IC)} }
  [void]$o.AppendLine("R$T"+($e -join $T)) }
} catch { [void]$o.AppendLine("E$T"+$_.Exception.Message) } finally { if($r){$r.Close()}; $x.Rollback(); $c.Close() }
[void]$o.AppendLine("S$T"+$env:COMPUTERNAME+$T+$who)
$m=New-Object IO.MemoryStream; $w=New-Object IO.Compression.GZipStream $m,([IO.Compression.CompressionMode]::Compress)
$b=[Text.Encoding]::UTF8.GetBytes($o.ToString()); $w.Write($b,0,$b.Length); $w.Close(); "BEGIN"+[Convert]::ToBase64String($m.ToArray())+"END"
"""


class Unreachable(RuntimeError):
    """The factory server did not answer over the channel."""


SAID: List[str] = []


def say(line: str) -> None:
    """Print it now; tests/conftest.py prints SAID again in pytest's summary."""
    SAID.append(line)
    print(line, file=sys.__stderr__, flush=True)


def _param(v) -> list:
    if isinstance(v, bool) or not isinstance(v, (int, datetime.datetime)):
        return ["s", str(v)]
    if isinstance(v, int):
        return ["i", v]
    return ["d", v.isoformat()]


def _cell(text: str):
    kind, rest = text[:1], text[1:]
    if kind == "n":
        return None
    if kind == "b":
        return bytes.fromhex(rest)
    if kind == "d":
        return datetime.datetime.fromisoformat(rest)
    if kind == "s":
        return base64.b64decode(rest).decode("utf-8")
    return int(rest) if re.fullmatch(r"-?\d+", rest) else float(rest)


class FactoryDatabase:
    name = "factory Database (DESKTOP-EJ87NUK over the channel, read only)"

    def __init__(self) -> None:
        self.shown = False

    def query(self, database: str, sql: str, params=()) -> List[dict]:
        """Run one SELECT on the factory server; rows as {column: value}."""
        check_read_only(sql)
        pieces = sql.split("?")
        if len(pieces) - 1 != len(params):
            raise ValueError("one ? per parameter")
        named = "".join(
            p + (f"@p{i}" if i < len(params) else "")
            for i, p in enumerate(pieces)
        )
        payload = {
            "db": database,
            "sql": named,
            "params": [_param(v) for v in params],
        }
        q = base64.b64encode(json.dumps(payload).encode()).decode()
        lines = self._call(PS.replace("__Q__", q))
        return self._rows(lines)

    def _call(self, ps: str) -> List[List[str]]:
        cmd = [sys.executable, "-W", "ignore", str(CHANNEL), "run", MACHINE]
        try:
            p = subprocess.run(
                [*cmd, ps],
                cwd=GALAXY,
                capture_output=True,
                text=True,
                timeout=240,
                check=False,
            )
        except (OSError, subprocess.TimeoutExpired) as e:
            raise Unreachable(type(e).__name__) from None
        m = re.search(r"BEGIN([A-Za-z0-9+/=\s]+)END", p.stdout)
        if not m:
            last = (p.stderr.strip().splitlines() or ["no answer"])[-1]
            raise Unreachable(f"channel exit {p.returncode}: {last[:160]}")
        try:
            text = gzip.decompress(base64.b64decode(m.group(1))).decode()
        except (OSError, EOFError, ValueError, zlib.error) as e:
            raise RuntimeError(
                "the answer was cut by the relay (about 24 KB): ask for "
                f"fewer rows ({type(e).__name__})"
            ) from None
        return [ln.split("\t") for ln in text.splitlines() if ln]

    def _rows(self, lines: List[List[str]]) -> List[dict]:
        errors = [ln[1] for ln in lines if ln[0] == "E"]
        if errors:
            raise RuntimeError("factory Database: " + errors[0])
        host, who = next(ln[1:3] for ln in lines if ln[0] == "S")
        if not self.shown:
            self.shown = True
            say(
                f"read only: SELECT checked by check_read_only, "
                f"ApplicationIntent=ReadOnly, Windows login {who} on {host}, "
                f"transaction rolled back"
            )
        head = next(ln[1:] for ln in lines if ln[0] == "H")
        return [
            dict(zip(head, map(_cell, ln[1:]))) for ln in lines if ln[0] == "R"
        ]

    def records(self, database: str, keys: Iterable[Key]) -> Dict[Key, str]:
        """SymCache hex of the records at (point id, 'YYYY-MM-DD hh:mm:ss')."""
        keys = list(keys)
        points = sorted({int(p) for p, _ in keys})
        times = sorted({t for _, t in keys})
        # Only ? placeholders are joined into the SQL text.
        sql = (
            "SELECT MpktInt AS point, DateTime AS measured_at, "  # noqa: S608
            "SymCache AS symcache FROM measva WHERE MpktInt IN ("
            + ",".join("?" * len(points))
            + ") AND CONVERT(varchar(19), DateTime, 120) IN ("
            + ",".join("?" * len(times))
            + ")"
        )
        rows = self.query(database, sql, (*points, *times))
        found = {
            (str(r["point"]), r["measured_at"].strftime("%Y-%m-%d %H:%M:%S")): (
                r["symcache"].hex().upper()
            )
            for r in rows
        }
        return {k: found[k] for k in keys if k in found}


class LocalCopy:
    name = "local copy (tests/fixtures, recorded from the factory Database)"

    def records(self, database: str, keys: Iterable[Key]) -> Dict[Key, str]:
        if database != "SITEDB":
            raise LookupError(f"no local copy of {database}")
        text = "".join(p.read_text() for p in sorted(SITEDB.glob("part_*.tsv")))
        rows = {
            (p, when): raw
            for p, _, when, raw in (ln.split("\t") for ln in text.splitlines())
        }
        return {k: rows[k] for k in keys if k in rows}


class ChosenDatabase:
    """The factory Database, or the local copy when it cannot be reached."""

    def __init__(self) -> None:
        self.source: Optional[object] = None

    def _use(self, source, why: str = "") -> None:
        self.source = source
        say(f"Database for this run: {source.name}{why}")

    def records(self, database: str, keys: Iterable[Key]) -> Dict[Key, str]:
        keys = list(keys)
        if self.source is None and os.environ.get(FORCE) == "local":
            self._use(LocalCopy(), f" ({FORCE}=local)")
        if self.source is None:
            factory = FactoryDatabase()
            try:
                got = factory.records(database, keys)
            except Unreachable as e:
                self._use(LocalCopy(), f" (factory server unreachable: {e})")
            else:
                self._use(factory)
                return got
        return self.source.records(database, keys)  # type: ignore[union-attr]


_CHOSEN = ChosenDatabase()


def open_database() -> ChosenDatabase:
    """The one Database every test in this run reads."""
    return _CHOSEN
