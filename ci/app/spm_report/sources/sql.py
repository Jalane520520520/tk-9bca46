from __future__ import annotations

import datetime
import importlib
import threading
import time
from typing import Any, Dict, List, Optional

from spm_report.config import Settings
from spm_report.faultlog import logger
from spm_report.measurement_catalog import (
    build_catalog,
    handheld_groups,
    has_missing_items,
    read_record,
    technique_names,
    untitled_records,
    user_unit,
)
from spm_report.model import Machine, Reading, setup_name
from spm_report.sources.measres import measres_values
from spm_report.sources.sql_errors import (
    DbError,
    DbTarget,
    friendly_error,
    port_hint,
)
from spm_report.sources.sql_queries import (
    check_read_only,
    load_queries,
)

CACHE_SECONDS = 20
SEARCH_AGAIN_SECONDS = 600
ROWS_PER_FETCH = 1000
FIRST_DAY, LAST_DAY = (
    datetime.datetime(1753, 1, 1),
    datetime.datetime(9999, 12, 31),
)  # SQL Server datetime 的范围
NO_NAME = "无设备名"


def _pick_driver(pyodbc) -> str:
    have = set(pyodbc.drivers())
    for d in (
        "ODBC Driver 18 for SQL Server",
        "ODBC Driver 17 for SQL Server",
        "SQL Server",
    ):
        if d in have:
            return d
    raise DbError(
        "未安装数据库驱动（ODBC Driver 18 for SQL Server），请联系供应商"
    )


def _odbc_value(v: str) -> str:
    if any(c in v for c in ";{}") or v != v.strip():
        return "{" + v.replace("}", "}}") + "}"
    return v


def connection_string(s: Settings, database: str, driver: str) -> str:
    """What the ODBC driver is given; ; { } and edge spaces in a value are braced, so no
    name (driver, server, database) nor login can add settings of its own."""
    parts = [
        "DRIVER={" + driver.replace("}", "}}") + "}",  # always braced
        f"SERVER={_odbc_value(s.server)}",
        f"DATABASE={_odbc_value(database)}",
        "ApplicationIntent=ReadOnly",
    ]
    sql_login = [f"UID={_odbc_value(s.user)}", f"PWD={_odbc_value(s.password)}"]
    parts += sql_login if s.auth == "sql" else ["Trusted_Connection=yes"]
    if driver.startswith("ODBC Driver 18"):
        parts.append("TrustServerCertificate=yes")
    return ";".join(parts)


class SqlSource:
    is_mock = False

    def __init__(
        self, settings: Settings, queries: Optional[Dict[str, str]] = None
    ):
        self.settings = settings
        self.queries = queries if queries is not None else load_queries()
        self._conns: Dict[str, Any] = {}
        self._cache: Dict[tuple, tuple] = {}
        self._older: Dict[tuple, tuple] = {}
        # 网页一打开会同时发几个请求，共用一条连接：同时查会撞（两台真测 11-03，设备/预览随机 503），排队查
        self._lock = threading.RLock()

    def _connect(self, database: str):
        if database in self._conns:
            return self._conns[database]
        import pyodbc

        s = self.settings
        driver = _pick_driver(pyodbc) if s.driver in ("", "auto") else s.driver
        try:
            conn = pyodbc.connect(
                connection_string(s, database, driver),
                autocommit=True,
                timeout=10,
            )
        except Exception as e:  # any driver error becomes a DbError
            remote = (
                s.mode == "远端"
                or "," in s.server
                or (s.mode != "本机" and not s.server.startswith("."))
            )
            raise DbError.from_driver(
                e,
                friendly_error(
                    e,
                    no_local=not remote and not scan_local(),
                    target=DbTarget(
                        server=s.server, remote=remote, auth=s.auth
                    ),
                ),
            ) from e
        self._conns[database] = conn
        return conn

    def _run(
        self, database: str, name: str, params: tuple = (), is_enough=None
    ) -> List[dict]:
        sql = self.queries.get(name, "")
        check_read_only(sql)
        with self._lock:
            if "MR_OLD3" in sql and not self._has_old_table(database):
                sql = "\n".join(
                    line for line in sql.splitlines() if "MR_OLD3" not in line
                )
            return self._run_locked(database, sql, params, is_enough)

    def _has_old_table(self, database: str) -> bool:
        key = ("old_table", database)
        hit = self._fresh(key)
        if hit is None:
            rows = self._run_locked(
                database, check_read_only(self.queries["old_table"]), ()
            )
            hit = self._keep(key, rows[0]["id"] is not None)
        return hit

    def _fresh(self, key: tuple):
        hit = self._cache.get(key)
        return (
            hit[1]
            if hit and time.monotonic() - hit[0] < CACHE_SECONDS
            else None
        )

    def _keep(self, key: tuple, value):
        now = time.monotonic()  # an age, not a time of day
        for old in [
            k
            for k, v in list(self._cache.items())
            if now - v[0] >= CACHE_SECONDS
        ]:
            self._cache.pop(old, None)
        self._cache[key] = (now, value)
        return value

    def _run_locked(
        self, database: str, sql: str, params: tuple, is_enough=None
    ) -> List[dict]:
        """is_enough：一批一批读，够了就停，返回空。"""
        conn = self._connect(database)
        try:
            cur = conn.cursor()
            try:
                cur.execute(sql, params)
                cols = [c[0] for c in cur.description]
                if is_enough:
                    while True:
                        batch = cur.fetchmany(ROWS_PER_FETCH)
                        if not batch or is_enough(
                            [dict(zip(cols, row)) for row in batch]
                        ):
                            return []
                return [dict(zip(cols, row)) for row in cur.fetchall()]
            finally:
                cur.close()
        except DbError:
            raise
        except Exception as e:  # any driver error becomes a DbError
            self._conns.pop(database, None)
            try:
                conn.close()
            except Exception:  # a broken connection may not close cleanly
                logger.exception("db_close_failed")
            self._cache.clear()
            raise DbError.from_driver(
                e,
                friendly_error(
                    e,
                    midway=True,
                    target=DbTarget(server=self.settings.server, remote=True),
                ),
            ) from e

    def list_databases(self) -> List[str]:
        if self.settings.databases:
            return list(self.settings.databases)
        rows = self._run("master", "databases")
        return [r["name"] for r in rows]

    def techniques(self, database: str) -> Dict[int, str]:
        rows = self._run(database, "techniques")
        return technique_names((r["assignment"], r["tech_name"]) for r in rows)

    def _user_values(self, database: str) -> Dict[int, tuple]:
        key = ("user_values", database)
        hit = self._fresh(key)
        if hit is not None:
            return hit
        found = {}
        if "user_techniques" in self.queries:
            for r in self._run(database, "user_techniques"):
                name = str(r["tech_name"] or "").strip()
                unit = user_unit(r["point_data"], name)
                if unit:
                    found[int(r["point_id"])] = (name, unit)
        return self._keep(key, found)

    def _older_records(self, database: str, records: List[dict]) -> List[dict]:
        """最新的记录里缺的值，以前的记录里可能有：只有缺的那几项技术才往前找，找齐就停。"""
        groups: Dict[tuple, list] = {}
        for r in records:
            if r.get("symcache"):
                groups.setdefault(
                    (int(r["assignment"]), str(r["tech_name"] or "").strip()),
                    [],
                ).append(bytes(r["symcache"]))
        out = []
        for (assignment, title), blobs in groups.items():
            if not has_missing_items(title, blobs):
                continue
            key = (database, assignment, title)
            searched, useful = self._older.get(key, (None, []))
            if has_missing_items(title, blobs + useful) and (
                searched is None
                or time.monotonic() - searched >= SEARCH_AGAIN_SECONDS
            ):
                useful = self._search_older(database, assignment, title, blobs)
                self._older[key] = (time.monotonic(), useful)
            out += [
                {"assignment": assignment, "tech_name": title, "symcache": b}
                for b in useful
            ]
        return out

    def _search_older(
        self, database: str, assignment: int, title: str, blobs: List[bytes]
    ) -> List[bytes]:
        useful: List[bytes] = []
        found: set = set()

        def is_enough(batch):
            for r in batch:
                blob = bytes(r["symcache"] or b"")
                values = set(read_record(blob, title)[1])
                if str(r["tech_name"]).strip() == title and not values <= found:
                    found.update(values)
                    useful.append(blob)
            return not has_missing_items(title, blobs + useful)

        self._run(database, "older_records", (assignment, title), is_enough)
        return useful

    def measurement_catalog(self, database: str):
        key = ("catalog", database)
        hit = self._fresh(key)
        if hit is not None:
            return hit
        try:
            techniques = self._run(database, "techniques")
            records = list(self._run(database, "measurement_catalog"))
            if "older_records" in self.queries:
                records += self._older_records(database, records)
            records += [
                {"assignment": 0, "tech_name": name, "user_unit": unit}
                for name, unit in self._user_values(database).values()
            ]
            if "untitled_records" in self.queries:
                rows = self._run(database, "untitled_records")
                records += untitled_records(rows)
            catalog = build_catalog(techniques, records)
            if "handheld_catalog" in self.queries:
                catalog += handheld_groups(
                    self._run(database, "handheld_catalog")
                )
        except DbError as e:
            if e.no_table or e.no_access:
                return []
            raise
        return self._keep(key, catalog)

    def list_machines(self, database: str) -> List[Machine]:
        try:
            rows = self._run(database, "machines")
            if "unnamed_machines" in self.queries:
                rows += [
                    dict(r, machine_name=NO_NAME)
                    for r in self._run(database, "unnamed_machines")
                ]
        except DbError as e:
            if e.no_table or e.no_access:
                return []
            raise
        return [
            Machine(
                str(r["machine_no"]),
                str(r["machine_no"]),
                str(r["machine_name"] or ""),
                str(r.get("machine_group") or ""),
            )
            for r in rows
        ]

    def readings(self, database: str, machine: Machine) -> List[Reading]:
        return self._readings(database, machine, "all", ["measurements"])

    def readings_in(
        self, database: str, machine: Machine, start=None, end=None
    ) -> List[Reading]:
        """每项技术最新的一条；给了开始或结束时间，再加上这段时间里的全部记录。"""
        if start is None and end is None:
            return self._readings(
                database, machine, "newest", ["measurements_newest"]
            )
        lo = min(max(start or FIRST_DAY, FIRST_DAY), LAST_DAY)
        hi = min(max(end or LAST_DAY, FIRST_DAY), LAST_DAY).replace(
            microsecond=0
        ) + datetime.timedelta(seconds=1)
        return self._readings(
            database,
            machine,
            "period",
            ["measurements_newest", "measurements_between"],
            (lo, hi),
        )

    def _readings(
        self,
        database: str,
        machine: Machine,
        kind: str,
        names: List[str],
        limits: tuple = (),
    ) -> List[Reading]:
        key = (database, machine.no, kind)
        hit = self._fresh(key)
        if hit is not None and hit[0] == limits:
            return list(hit[1])
        points = self._run(database, "points", (machine.no,))
        meas: Dict[int, dict] = {}
        for name in names:
            for r in self._run(
                database,
                name,
                (machine.no,)
                + (limits if name == "measurements_between" else ()),
            ):
                meas.setdefault(int(r["point_id"]), {}).setdefault(
                    (r.get("assignment"), r.get("tech_name"), r["measured_at"]),
                    r,
                )
        here = {int(p["point_id"]) for p in points}
        user = self._user_values(database)
        typed = measres_values(
            self.queries,
            lambda name: self._run(database, name, (machine.no,)),
            {point: v for point, v in user.items() if point in here},
        )
        rows: List[Reading] = []
        for p in points:
            got = False
            for value in typed.get(int(p["point_id"]), []):
                name = str(p["point_name"] or "")
                rows.append(Reading(str(p["point_no"]), name, *value))
                got = True
            for r in meas.get(int(p["point_id"]), {}).values():
                fields, vals = read_record(
                    r["symcache"], str(r.get("tech_name") or "")
                )
                setup = setup_name(r.get("tech_name"), r["assignment"])
                for vkey, label, unit in fields:
                    rows.append(
                        Reading(
                            str(p["point_no"]),
                            str(p["point_name"] or ""),
                            label,
                            vals.get(vkey),
                            unit,
                            r["measured_at"],
                            setup=setup,
                        )
                    )
                    got = True
            if not got:
                rows.append(
                    Reading.empty(
                        str(p["point_no"]), str(p["point_name"] or "")
                    )
                )
        self._keep(key, (limits, rows))
        return list(rows)

    def check(self, database: str) -> List[str]:
        lines = []
        row = (
            self._connect(database)
            .cursor()
            .execute("SELECT @@VERSION")
            .fetchone()
        )
        ver = row[0] if row else "（未返回版本号）"
        lines.append("连接成功：" + ver.splitlines()[0])
        for name in ("databases", "machines"):
            try:
                rows = self._run(
                    "master" if name == "databases" else database, name
                )
                lines.append(f"{name}：{len(rows)} 行")
            except (
                DbError
            ) as e:  # _run turns every driver failure into a DbError
                lines.append(f"{name}：出错 {e}")
        return lines

    def close(self) -> None:
        with self._lock:  # 别的请求正在读时不能关：读到一半关掉，整个程序会闪退（12-15 现场换数据库）
            for c in self._conns.values():
                try:
                    c.close()
                except Exception:  # a broken connection may not close cleanly
                    logger.exception("db_close_failed")
            self._conns.clear()


def test_connection(settings: Settings) -> List[str]:
    try:
        importlib.import_module("pyodbc")  # is the driver there at all
    except ImportError:
        raise RuntimeError(
            "本机缺少数据库组件（pyodbc），请重新安装软件"
        ) from None
    src = SqlSource(
        settings,
        {
            "databases": "SELECT name FROM sys.databases WHERE database_id > 4 ORDER BY name"
        },
    )
    try:
        return [r["name"] for r in src._run("master", "databases")]
    except DbError as e:
        text = str(e)
        if text.startswith("连接已中断"):
            text = f"无法连接到主机 {settings.server}：{port_hint(settings.server)}"
        raise RuntimeError(text) from None
    finally:
        src.close()


def scan_local() -> List[str]:
    try:
        import winreg
    except ImportError:
        return []
    out = []
    for view in (winreg.KEY_WOW64_64KEY, winreg.KEY_WOW64_32KEY):
        try:
            k = winreg.OpenKey(
                winreg.HKEY_LOCAL_MACHINE,
                r"SOFTWARE\Microsoft\Microsoft SQL Server\Instance Names\SQL",
                0,
                winreg.KEY_READ | view,
            )
        except OSError:
            continue
        i = 0
        while True:
            try:
                name = winreg.EnumValue(k, i)[0]
            except OSError:
                break
            inst = "." if name == "MSSQLSERVER" else ".\\" + name
            if inst not in out:
                out.append(inst)
            i += 1
    return out
