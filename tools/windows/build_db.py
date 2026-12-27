import csv
import datetime
import subprocess
import sys
import time
import winreg
from pathlib import Path

import pyodbc

NOTES = Path(sys.argv[1])
INSTANCE = sys.argv[2] if len(sys.argv) > 2 else "SQLEXPRESS"
SQL_AND_WINDOWS_LOGIN = 2
SERVER = ".\\" + INSTANCE
READER, READER_PW = "spm_reader", "Spm#Read2026"
csv.field_size_limit(10**9)
DRV = next(
    d
    for d in (
        "ODBC Driver 18 for SQL Server",
        "ODBC Driver 17 for SQL Server",
        "SQL Server",
    )
    if d in pyodbc.drivers()
)
print("用驱动", DRV)


def conn(db="master", **kw):
    return pyodbc.connect(
        f"DRIVER={{{DRV}}};SERVER={kw.get('server', SERVER)};DATABASE={db};"
        f"{kw.get('auth', 'Trusted_Connection=yes')};TrustServerCertificate=yes",
        autocommit=True,
        timeout=15,
    )


def rows(name):
    with open(NOTES / name, encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def day(s):
    return datetime.datetime.strptime(s.strip(), "%d/%m/%Y %H:%M:%S")


def enable_mixed_and_tcp():
    base = r"SOFTWARE\Microsoft\Microsoft SQL Server"
    inst = winreg.QueryValueEx(
        winreg.OpenKey(
            winreg.HKEY_LOCAL_MACHINE, base + r"\Instance Names\SQL"
        ),
        INSTANCE,
    )[0]
    k = winreg.OpenKey(
        winreg.HKEY_LOCAL_MACHINE,
        f"{base}\\{inst}\\MSSQLServer",
        0,
        winreg.KEY_SET_VALUE,
    )
    winreg.SetValueEx(
        k, "LoginMode", 0, winreg.REG_DWORD, SQL_AND_WINDOWS_LOGIN
    )
    if INSTANCE == "SQLEXPRESS":
        tcp = f"{base}\\{inst}\\MSSQLServer\\SuperSocketNetLib\\Tcp"
        winreg.SetValueEx(
            winreg.OpenKey(
                winreg.HKEY_LOCAL_MACHINE, tcp, 0, winreg.KEY_SET_VALUE
            ),
            "Enabled",
            0,
            winreg.REG_DWORD,
            1,
        )
        ipall = winreg.OpenKey(
            winreg.HKEY_LOCAL_MACHINE, tcp + r"\IPAll", 0, winreg.KEY_SET_VALUE
        )
        winreg.SetValueEx(ipall, "TcpPort", 0, winreg.REG_SZ, "1433")
        winreg.SetValueEx(ipall, "TcpDynamicPorts", 0, winreg.REG_SZ, "")
    subprocess.run(
        [
            "powershell",
            "-NoProfile",
            "-Command",
            "Restart-Service 'MSSQL$" + INSTANCE + "' -Force",
        ],
        check=True,
    )
    subprocess.run(
        [
            "netsh",
            "advfirewall",
            "firewall",
            "add",
            "rule",
            "name=SQL1433",
            "dir=in",
            "action=allow",
            "protocol=TCP",
            "localport=1433",
        ],
        check=False,
    )
    time.sleep(8)


def main():
    c = conn()
    cur = c.cursor()
    cur.execute(
        "IF DB_ID('BONM') IS NOT NULL BEGIN ALTER DATABASE BONM SET SINGLE_USER WITH ROLLBACK IMMEDIATE; DROP DATABASE BONM END"
    )
    cur.execute("CREATE DATABASE BONM")
    b = conn("BONM")
    cur = b.cursor()
    cur.execute(
        "CREATE TABLE COMPREG (CompIntno int, CompNumber nvarchar(50), CompName nvarchar(200))"
    )
    cur.execute(
        "CREATE TABLE MPKT (MpIntno int, MpNumber nvarchar(50), MpCompno nvarchar(50), MpName nvarchar(200), MpMachineInt int)"
    )
    cur.execute(
        "CREATE TABLE MPKT_TECH (ID int, MpktInt int, TechType int, AssType int, AssInt int, TechName nvarchar(200))"
    )
    cur.execute(
        "CREATE TABLE measva (IntNo int IDENTITY(1,1), MpktInt int, AssignmentInt int, [DateTime] datetime, SymCache varbinary(max))"
    )
    for r in rows("设备表.csv"):
        cur.execute(
            "INSERT INTO COMPREG VALUES (?,?,?)",
            int(r["CompIntno"]),
            r["CompNumber"],
            r["CompName"],
        )
    for r in rows("测点表.csv"):
        cur.execute(
            "INSERT INTO MPKT VALUES (?,?,?,?,?)",
            int(r["MpIntno"]),
            r["MpNumber"],
            r["MpCompno"],
            r["MpName"],
            int(r["MpMachineInt"] or 0),
        )
    for r in rows("测量技术表.csv"):
        cur.execute(
            "INSERT INTO MPKT_TECH VALUES (?,?,?,?,?,?)",
            int(r["ID"]),
            int(r["MpktInt"]),
            int(r["TechType"]),
            int(r["AssType"]),
            int(r["AssInt"]),
            r["TechName"],
        )
    seen, n = set(), 0
    for name in ("所有测点最近两条data.csv", "无标题.csv"):
        for r in rows(name):
            key = (r["MpktInt"], r["AssignmentInt"], r["DateTime"])
            if key in seen:
                continue
            seen.add(key)
            cur.execute(
                "INSERT INTO measva (MpktInt, AssignmentInt, [DateTime], SymCache) VALUES (?,?,?,?)",
                int(r["MpktInt"]),
                int(r["AssignmentInt"]),
                day(r["DateTime"]),
                bytes.fromhex(r["symcache_hex"]),
            )
            n += 1
    print(
        "导入：设备",
        len(rows("设备表.csv")),
        "测点",
        len(rows("测点表.csv")),
        "技术",
        len(rows("测量技术表.csv")),
        "measva",
        n,
    )
    cur2 = c.cursor()
    cur2.execute(f"IF SUSER_ID('{READER}') IS NOT NULL DROP LOGIN {READER}")
    cur2.execute(
        f"CREATE LOGIN {READER} WITH PASSWORD='{READER_PW}', CHECK_POLICY=OFF"
    )
    cur.execute(f"CREATE USER {READER} FOR LOGIN {READER}")
    cur.execute(f"ALTER ROLE db_datareader ADD MEMBER {READER}")
    c.close()
    b.close()
    enable_mixed_and_tcp()
    print("已打开 SQL 登录和 TCP 1433，只读账号", READER)


if __name__ == "__main__":
    main()
