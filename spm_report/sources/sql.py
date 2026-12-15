from __future__ import annotations

import datetime
import re
import threading
import time
from collections import Counter
from pathlib import Path
from typing import Any, Dict, List, Optional

from spm_report.config import ROOT, Settings
from spm_report.measurement_catalog import (
    build_catalog,
    items_missing,
    read_record,
    user_unit,
)
from spm_report.model import Machine, Reading

QUERIES_PATH = ROOT / "queries.sql"
CACHE_SECONDS = 20
SEARCH_AGAIN_SECONDS = 600
BATCH = 1000
FIRST_DAY, LAST_DAY = (
    datetime.datetime(1753, 1, 1),
    datetime.datetime(9999, 12, 31),
)  # SQL Server datetime 的范围
NO_NAME = "无设备名"

_FORBIDDEN = re.compile(
    r"\b(INSERT|UPDATE|DELETE|MERGE|ALTER|DROP|CREATE|EXEC|EXECUTE|TRUNCATE|GRANT|REVOKE|DENY|"
    r"BACKUP|RESTORE|DBCC|SHUTDOWN|KILL|INTO|OPENROWSET|OPENQUERY|SP_\w+|XP_\w+)\b",
    re.IGNORECASE,
)


class ReadOnlyViolation(ValueError):
    pass


class DbError(RuntimeError):
    no_table = False
    no_access = False


def _port_hint(server: str) -> str:
    port = server.rsplit(",", 1)[1].strip() if "," in server else "1433"
    tail = "" if port == "1433" else "（默认 1433）"
    return f"请检查服务器地址、端口 {port}{tail} 和防火墙设置"


def _not_spm(e: Exception) -> tuple:
    text = str(e)
    return (
        "invalid object name" in text.lower() or "对象名" in text,
        "cannot open database" in text.lower() or "4060" in text,
    )


def friendly_error(  # noqa: PLR0913
    e: Exception,
    server: str,
    remote: bool,
    midway: bool = False,
    no_local: bool = False,
    auth: str = "",
) -> str:
    text = str(e)
    low = text.lower()
    if (
        "18452" in low
        or "不受信任的域" in text
        or "untrusted domain" in low
        or (
            remote
            and auth == "windows"
            and ("18456" in low or "登录失败" in text or "login failed" in low)
        )
    ):
        return "连接远端主机时，请使用「SQL 身份验证」"
    if "login failed" in low or "18456" in low or "登录失败" in text:
        return "登录失败：账号或密码错误"
    if no_local:
        return "本机未安装 SQL Server，请选择「远端主机」"
    if midway:
        return "连接已中断，请重试"
    if "\\" in server and (
        "08001" in low
        or "instance" in low
        or "timeout" in low
        or "unable to complete" in low
        or "could not open a connection" in low
        or "named pipes" in low
        or "error locating" in low
    ):
        return f"未找到 {server}，请改为填写服务器 IP 地址和端口（如 192.168.1.10,1433）"
    if "im002" in low or "data source name not found" in low:
        return "未安装数据库驱动（ODBC Driver 18 for SQL Server），请联系供应商"
    # 10054 / 08S01 = 连接被对方断开（主机重启、网络掉线；两台真测 11-03 曾显示成「检查账号和密码」）
    if (
        "08001" in low
        or "timeout" in low
        or "hyt00" in low
        or "10060" in low
        or "10061" in low
        or "could not open" in low
        or "10054" in low
        or "08s01" in low
        or "communication link failure" in low
        or "forcibly closed" in low
        or "强迫关闭" in text
    ):
        if remote:
            return f"无法连接到主机 {server}：{_port_hint(server)}"
        return f"无法连接到本机数据库 {server}，请启动 SQL Server 服务"
    code = re.findall(r"\((\d{3,5})\)", text)
    return "连接失败，请检查服务器地址、账号和密码" + (
        f"（错误号 {code[-1]}）" if code else ""
    )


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
        parts = [
            f"DRIVER={{{driver}}}",
            f"SERVER={s.server}",
            f"DATABASE={database}",
            "ApplicationIntent=ReadOnly",
        ]
        if s.auth == "sql":
            parts += [
                f"UID={_odbc_value(s.user)}",
                f"PWD={_odbc_value(s.password)}",
            ]
        else:
            parts.append("Trusted_Connection=yes")
        if driver.startswith("ODBC Driver 18"):
            parts.append("TrustServerCertificate=yes")
        try:
            conn = pyodbc.connect(";".join(parts), autocommit=True, timeout=10)
        except Exception as e:  # noqa: BLE001
            remote = (
                s.mode == "远端"
                or "," in s.server
                or (s.mode != "本机" and not s.server.startswith("."))
            )
            err = DbError(
                friendly_error(
                    e,
                    s.server,
                    remote,
                    no_local=(not remote and not scan_local()),
                    auth=s.auth,
                )
            )
            err.no_table, err.no_access = _not_spm(e)
            raise err from None
        self._conns[database] = conn
        return conn

    def _run(  # noqa: PLR0913
        self, database: str, name: str, params: tuple = (), enough=None
    ) -> List[dict]:
        sql = self.queries.get(name, "")
        check_read_only(sql)
        with self._lock:
            if "MR_OLD3" in sql and not self._has_old_table(database):
                sql = "\n".join(
                    line for line in sql.splitlines() if "MR_OLD3" not in line
                )
            return self._run_locked(database, sql, params, enough)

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
        return hit[1] if hit and time.time() - hit[0] < CACHE_SECONDS else None  # noqa: TID251

    def _keep(self, key: tuple, value):
        now = time.time()  # noqa: TID251
        for old in [
            k
            for k, v in list(self._cache.items())
            if now - v[0] >= CACHE_SECONDS
        ]:
            self._cache.pop(old, None)
        self._cache[key] = (now, value)
        return value

    def _run_locked(  # noqa: PLR0913
        self, database: str, sql: str, params: tuple, enough=None
    ) -> List[dict]:
        """enough：一批一批读，够了就停，返回空。"""
        conn = self._connect(database)
        try:  # noqa: PLR1702
            cur = conn.cursor()
            try:
                cur.execute(sql, params)
                cols = [c[0] for c in cur.description]
                if enough:
                    while True:
                        batch = cur.fetchmany(BATCH)
                        if not batch or enough(
                            [dict(zip(cols, row)) for row in batch]
                        ):
                            return []
                return [dict(zip(cols, row)) for row in cur.fetchall()]
            finally:
                cur.close()
        except DbError:
            raise
        except Exception as e:  # noqa: BLE001
            self._conns.pop(database, None)
            try:
                conn.close()
            except Exception:  # noqa: BLE001, S110
                pass
            self._cache.clear()
            err = DbError(
                friendly_error(e, self.settings.server, True, midway=True)
            )
            err.no_table, err.no_access = _not_spm(e)
            raise err from None

    def list_databases(self) -> List[str]:
        if self.settings.databases:
            return list(self.settings.databases)
        rows = self._run("master", "databases")
        return [r["name"] for r in rows]

    def techniques(self, database: str) -> Dict[int, str]:
        seen: Dict[int, Counter] = {}
        for r in self._run(database, "techniques"):
            seen.setdefault(int(r["assignment"]), Counter())[
                str(r["tech_name"]).strip()
            ] += 1
        return {a: c.most_common(1)[0][0] for a, c in sorted(seen.items())}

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
            if not items_missing(title, blobs):
                continue
            key = (database, assignment, title)
            searched, useful = self._older.get(key, (0, []))
            if (
                items_missing(title, blobs + useful)
                and time.time() - searched >= SEARCH_AGAIN_SECONDS  # noqa: TID251
            ):
                useful = self._search_older(database, assignment, title, blobs)
                self._older[key] = (time.time(), useful)  # noqa: TID251
            out += [
                {"assignment": assignment, "tech_name": title, "symcache": b}
                for b in useful
            ]
        return out

    def _search_older(  # noqa: PLR0913
        self, database: str, assignment: int, title: str, blobs: List[bytes]
    ) -> List[bytes]:
        useful: List[bytes] = []
        found: set = set()

        def enough(batch):
            for r in batch:
                blob = bytes(r["symcache"] or b"")
                values = set(read_record(blob, title)[1])
                if str(r["tech_name"]).strip() == title and not values <= found:
                    found.update(values)
                    useful.append(blob)
            return not items_missing(title, blobs + useful)

        self._run(database, "older_records", (assignment, title), enough)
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
            catalog = build_catalog(techniques, records)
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

    def readings_in(  # noqa: PLR0913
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

    def _readings(  # noqa: PLR0913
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
        user = self._user_values(database)
        extra: Dict[int, list] = {}
        if any(int(p["point_id"]) in user for p in points):
            for r in self._run(database, "user_values", (machine.no,)):
                extra.setdefault(int(r["point_id"]), []).append(r)
        rows: List[Reading] = []
        for p in points:
            got = False
            if int(p["point_id"]) in user:
                label, unit = user[int(p["point_id"])]
                for r in extra.get(int(p["point_id"]), []):
                    rows.append(
                        Reading(
                            str(p["point_no"]),
                            str(p["point_name"] or ""),
                            label,
                            float(r["value"]),
                            unit,
                            r["measured_at"],
                        )
                    )
                    got = True
            for r in meas.get(int(p["point_id"]), {}).values():
                fields, vals = read_record(
                    r["symcache"], str(r.get("tech_name") or "")
                )
                setup = (
                    str(r.get("tech_name") or "").strip()
                    or f"测量技术 {r['assignment']}"
                )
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
                    Reading(
                        str(p["point_no"]),
                        str(p["point_name"] or ""),
                        "",
                        None,
                        "",
                        None,
                    )
                )
        self._keep(key, (limits, rows))
        return list(rows)

    def check(self, database: str) -> List[str]:
        lines = []
        ver = (
            self._connect(database)  # pyright: ignore[reportOptionalSubscript]
            .cursor()
            .execute("SELECT @@VERSION")
            .fetchone()[0]
        )
        lines.append("连接成功：" + ver.splitlines()[0])
        for name in ("databases", "machines"):
            try:
                rows = self._run(
                    "master" if name == "databases" else database, name
                )
                lines.append(f"{name}：{len(rows)} 行")
            except Exception as e:  # noqa: BLE001
                lines.append(f"{name}：出错 {e}")
        return lines

    def close(self) -> None:
        with self._lock:  # 别的请求正在读时不能关：读到一半关掉，整个程序会闪退（12-15 现场换数据库）
            for c in self._conns.values():
                try:
                    c.close()
                except Exception:  # noqa: BLE001, S110
                    pass
            self._conns.clear()


def test_connection(settings: Settings) -> List[str]:
    try:
        import pyodbc  # noqa: F401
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
            text = f"无法连接到主机 {settings.server}：{_port_hint(settings.server)}"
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
