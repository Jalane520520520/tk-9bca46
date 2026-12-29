"""Start (or reuse) a local SQL Server 2019 holding the recorded BONM export.

Usage: python sql_up.py [--rebuild]

Runs container verify-spm-sql in the colima VM verify-spm, on 127.0.0.1:1433
only, and leaves it running. Builds database BONM from the recorded export
with the read-only login spm_reader, unless a finished build is there already
or --rebuild is given. Keeps the logins in verify-evidence/sqlserver.env.
"""

import argparse
import csv
import datetime
import json
import os
import secrets
import subprocess
import sys
import time
from pathlib import Path

import pyodbc

ROOT = Path(__file__).resolve().parents[4]
EXPORT = ROOT / "tests/fixtures/bonm_export_2026-10-08"
ENV = ROOT / "verify-evidence/sqlserver.env"
NAME, PROFILE = "verify-spm-sql", "verify-spm"
IMAGE = "mcr.microsoft.com/mssql/server:2019-latest"
READER = "spm_reader"
DOCKER = {
    **os.environ,
    "DOCKER_HOST": f"unix://{Path.home()}/.colima/{PROFILE}/docker.sock",
    "DOCKER_CONFIG": str(Path.home() / ".colima/verify-spm-dockercfg"),
}
csv.field_size_limit(10**9)


def say(text):
    sys.stdout.write(text + "\n")
    sys.stdout.flush()


def docker(*args, check=True):
    return subprocess.run(
        ["docker", *args],
        env=DOCKER,
        capture_output=True,
        text=True,
        check=check,
    )


def logins():
    if ENV.exists():
        return json.loads(ENV.read_text())
    ENV.parent.mkdir(parents=True, exist_ok=True)
    made = {
        "server": "127.0.0.1",
        "sa_password": "Sa-" + secrets.token_urlsafe(12) + "9a!",
        "reader": READER,
        "reader_password": "Rd-" + secrets.token_urlsafe(12) + "9a!",
    }
    ENV.write_text(json.dumps(made, indent=1))
    ENV.chmod(0o600)
    return made


def vm_up():
    got = subprocess.run(
        ["colima", "status", PROFILE], capture_output=True, text=True
    )
    if got.returncode != 0:
        say(f"starting colima {PROFILE}")
        subprocess.run(
            [
                "colima",
                "start",
                PROFILE,
                "--vm-type",
                "vz",
                "--vz-rosetta",
                "--arch",
                "aarch64",
                "--cpu",
                "2",
                "--memory",
                "4",
                "--disk",
                "20",
                "--runtime",
                "docker",
            ],
            check=True,
        )


def container_up(sa):
    state = docker("inspect", "-f", "{{.State.Running}}", NAME, check=False)
    if state.stdout.strip() == "true":
        return
    if state.returncode == 0:
        docker("start", NAME)
        return
    say(f"creating container {NAME}")
    docker(
        "run",
        "-d",
        "--name",
        NAME,
        "--platform",
        "linux/amd64",
        "--restart",
        "unless-stopped",
        "-p",
        "127.0.0.1:1433:1433",
        "-e",
        "ACCEPT_EULA=Y",
        "-e",
        "MSSQL_PID=Developer",
        "-e",
        f"MSSQL_SA_PASSWORD={sa}",
        IMAGE,
    )


def conn(sa, db="master"):
    return pyodbc.connect(
        "DRIVER={ODBC Driver 18 for SQL Server};SERVER=127.0.0.1;"
        f"DATABASE={db};UID=sa;PWD={sa};TrustServerCertificate=yes",
        autocommit=True,
        timeout=5,
    )


def wait_ready(sa):
    for _ in range(120):
        try:
            return conn(sa)
        except pyodbc.Error:
            time.sleep(2)
    raise SystemExit(
        f"SQL Server did not accept the sa login within 240 s; see: docker logs {NAME}"
    )


def rows(*names):
    for name in names:
        with open(EXPORT / name, encoding="utf-8-sig") as f:
            yield from csv.DictReader(f)


def export_time(text):
    return datetime.datetime.strptime(text.strip(), "%d/%m/%Y %H:%M:%S")


def build(master, sa, test_logins):
    cur = master.cursor()
    for (sid,) in cur.execute(
        "SELECT session_id FROM sys.dm_exec_sessions WHERE login_name = ?",
        READER,
    ).fetchall():
        cur.execute(f"KILL {int(sid)}")
    cur.execute(
        "IF DB_ID('BONM') IS NOT NULL BEGIN ALTER DATABASE BONM SET SINGLE_USER "
        "WITH ROLLBACK IMMEDIATE; DROP DATABASE BONM END"
    )
    cur.execute("CREATE DATABASE BONM")
    bonm = conn(sa, "BONM").cursor()
    bonm.fast_executemany = True
    bonm.execute(
        "CREATE TABLE COMPREG (CompIntno int, CompNumber nvarchar(50), CompName nvarchar(200))"
    )
    bonm.execute(
        "CREATE TABLE MPKT (MpIntno int, MpNumber nvarchar(50), MpCompno nvarchar(50), MpName nvarchar(200), MpMachineInt int, MpData varbinary(max) NULL)"
    )
    bonm.execute(
        "CREATE TABLE MEASRES (MrMpIntno int, MrDateTime datetime, Alt1 float NULL, dBm_dBc int NULL)"
    )
    bonm.execute(
        "CREATE TABLE MPKT_TECH (ID int, MpktInt int, TechType int, AssType int, AssInt int, TechName nvarchar(200))"
    )
    bonm.execute(
        "CREATE TABLE measva (IntNo int IDENTITY(1,1), MpktInt int, AssignmentInt int, [DateTime] datetime, SymCache varbinary(max))"
    )
    bonm.executemany(
        "INSERT INTO COMPREG VALUES (?,?,?)",
        [
            (int(r["CompIntno"]), r["CompNumber"], r["CompName"])
            for r in rows("设备表.csv")
        ],
    )
    bonm.executemany(
        "INSERT INTO MPKT (MpIntno, MpNumber, MpCompno, MpName, MpMachineInt) VALUES (?,?,?,?,?)",
        [
            (
                int(r["MpIntno"]),
                r["MpNumber"],
                r["MpCompno"],
                r["MpName"],
                int(r["MpMachineInt"] or 0),
            )
            for r in rows("测点表.csv")
        ],
    )
    bonm.executemany(
        "INSERT INTO MPKT_TECH VALUES (?,?,?,?,?,?)",
        [
            (
                int(r["ID"]),
                int(r["MpktInt"]),
                int(r["TechType"]),
                int(r["AssType"]),
                int(r["AssInt"]),
                r["TechName"],
            )
            for r in rows("测量技术表.csv")
        ],
    )
    parts = sorted(
        p.name for p in EXPORT.glob("所有测点最近两条data.part*.csv")
    )
    seen, values = set(), []
    for r in rows(*parts, "无标题.csv"):
        key = (r["MpktInt"], r["AssignmentInt"], r["DateTime"])
        if key not in seen:
            seen.add(key)
            values.append(
                (
                    int(r["MpktInt"]),
                    int(r["AssignmentInt"]),
                    export_time(r["DateTime"]),
                    bytes.fromhex(r["symcache_hex"]),
                )
            )
    bonm.fast_executemany = False
    for v in values:
        bonm.execute(
            "INSERT INTO measva (MpktInt, AssignmentInt, [DateTime], SymCache) VALUES (?,?,?,?)",
            *v,
        )
    cur.execute(f"IF SUSER_ID('{READER}') IS NOT NULL DROP LOGIN {READER}")
    cur.execute(
        f"CREATE LOGIN {READER} WITH PASSWORD='{test_logins['reader_password']}', CHECK_POLICY=OFF"
    )
    bonm.execute(f"CREATE USER {READER} FOR LOGIN {READER}")
    bonm.execute(f"ALTER ROLE db_datareader ADD MEMBER {READER}")
    say(f"built BONM: measva {len(values)} rows, read-only login {READER}")


def is_bonm_built(master, sa):
    bonm_id = master.cursor().execute("SELECT DB_ID('BONM')").fetchone()[0]
    if bonm_id is None:
        return False
    readers = (
        conn(sa, "BONM")
        .cursor()
        .execute(
            "SELECT COUNT(*) FROM sys.database_principals WHERE name = ?",
            READER,
        )
        .fetchone()[0]
    )
    return readers > 0


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--rebuild", action="store_true")
    arguments = parser.parse_args()
    test_logins = logins()
    sa = test_logins["sa_password"]
    vm_up()
    container_up(sa)
    master = wait_ready(sa)
    if arguments.rebuild or not is_bonm_built(master, sa):
        build(master, sa, test_logins)
    counts = (
        conn(sa, "BONM")
        .cursor()
        .execute(
            "SELECT (SELECT COUNT(*) FROM COMPREG),(SELECT COUNT(*) FROM MPKT),"
            "(SELECT COUNT(*) FROM MPKT_TECH),(SELECT COUNT(*) FROM measva),@@VERSION"
        )
        .fetchone()
    )
    say(
        f"ready: 127.0.0.1:1433 BONM COMPREG={counts[0]} MPKT={counts[1]} MPKT_TECH={counts[2]} measva={counts[3]}"
    )
    say(counts[4].splitlines()[0])
    say(f"logins: {ENV}")


if __name__ == "__main__":
    main()
