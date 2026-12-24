import datetime
import sqlite3

from spm_report import decode
from spm_report.config import Settings
from spm_report.sources.sql import SqlSource, load_queries
from tests.records import add_handheld_column, record
from tests.test_grey_list import settings_blob

OLD, NEW = (
    datetime.datetime(2024, 7, 17, 10, 23),
    datetime.datetime(2024, 7, 23, 9, 53),
)


SHOCK = (decode.SHOCK, "高清冲击脉冲", {"RPM": 1494, "HDm": 35, "HDc": 7})


SPEED = (
    decode.VIBRATION,
    "振动速度",
    {
        "RPM": 1494,
        "位移Rms": 1,
        "速度Rms": 2,
        "加速度Rms": 3,
        "速度峰值": 4,
        "速度峰峰值": 5,
    },
)


ENVELOPE = (decode.ENVELOPE, "高清包络", {"RPM": 1494, "HDrp": 21})


ITEMS = [
    "HDm",
    "HDc",
    "位移 Rms",
    "速度 RMS",
    "加速度 Rms",
    "速度峰值",
    "速度峰峰值",
    "HDrp",
    "轴承温度",
]


# 和现场 A-0001 一样：每个测点测的东西不同，05 只有包络，06 什么都没有
SITE = {
    1: [(SHOCK, OLD), (SHOCK, NEW)],
    2: [(SPEED, NEW), (ENVELOPE, OLD)],
    3: [(SHOCK, OLD)],
    4: [(SPEED, NEW), (ENVELOPE, NEW), (SHOCK, NEW)],
    5: [(ENVELOPE, OLD), (ENVELOPE, NEW)],
    6: [],
}


sqlite3.register_converter(
    "STAMP", lambda b: datetime.datetime.fromisoformat(b.decode())
)


def stored(values):
    return (
        bytes.fromhex("0001000902")
        if "HDm" in values and "HDc" not in values
        else None
    )


def source(site=SITE, temperature=(4, OLD), broken=(), old_table=True):
    db = sqlite3.connect(":memory:", detect_types=sqlite3.PARSE_DECLTYPES)
    db.executescript("""
        CREATE TABLE COMPREG (CompNumber TEXT, CompName TEXT);
        CREATE TABLE MPKT (MpIntno INT, MpNumber TEXT, MpCompno TEXT, MpName TEXT, MpData BLOB);
        CREATE TABLE MPKT_TECH (MpktInt INT, AssInt INT, TechType INT, TechName TEXT);
        CREATE TABLE measva (MpktInt INT, AssignmentInt INT, DateTime STAMP, SymCache BLOB);
        CREATE TABLE MEASRES (MrMpIntno INT, MrDateTime STAMP, Alt1 REAL);
        INSERT INTO COMPREG VALUES ('   A-0001', '试验台');
    """)
    add_handheld_column(db)
    if old_table:
        db.execute(
            "CREATE TABLE MR_OLD3 (MpktInt INT, AssInt INT, StartDT STAMP, SymCache BLOB)"
        )
    db.create_function("OBJECT_ID", 1, lambda name: 1 if old_table else None)
    src = SqlSource(Settings(databases=["SITEDB"]), load_queries())
    src._conns["SITEDB"] = db
    for point, saved in site.items():
        add_point(
            src,
            point,
            "   A-0001",
            f"A-0001-0{point}",
            [made_up(point, one, broken) for one in saved],
            name=f"点{point}",
        )
    if temperature:
        point, at = temperature
        db.execute("INSERT INTO MPKT_TECH VALUES (?,0,9,'轴承温度')", (point,))
        db.execute(
            "INSERT INTO MEASRES VALUES (?,?,30.9)", (point, at.isoformat(" "))
        )
    return src


def made_up(point, saved, broken=()):
    """The SymCache record of one made-up ((family, title, values), time)."""
    (family, title, values), at = saved
    marker = (
        bytes.fromhex("ffffffffff") if (point, at) in broken else stored(values)
    )
    return record(
        family, title, values, family + 1, marker=marker, measured_at=at
    )


def add_point(
    src,
    point,
    machine,
    number,
    saved=(),
    technique=None,
    temperature=None,
    name="轴承座",
):
    """One Measuring point row, machine as MpCompno stores it, and its records.

    saved: SymCache records, stored under the assignment, time and setup name each
    one holds; technique: a setup with no record; temperature: (time, value) of a
    bearing temperature Reading."""
    db = src._conns["SITEDB"]
    db.execute(
        "INSERT INTO MPKT VALUES (?,?,?,?,?)",
        (point, number, machine, name, settings_blob("轴承温度", "摄氏度")),
    )
    setups = set()
    for data in saved:
        rec = decode.parse_record(data)
        if rec.assignment not in setups:
            setups.add(rec.assignment)
            db.execute(
                "INSERT INTO MPKT_TECH VALUES (?,?,6,?)",
                (point, rec.assignment, rec.title),
            )
        db.execute(
            "INSERT INTO measva VALUES (?,?,?,?)",
            (point, rec.assignment, rec.measured_at.isoformat(" "), data),
        )
    if technique:
        db.execute("INSERT INTO MPKT_TECH VALUES (?,7,6,?)", (point, technique))
    if temperature:
        db.execute("INSERT INTO MPKT_TECH VALUES (?,0,9,'轴承温度')", (point,))
        db.execute(
            "INSERT INTO MEASRES VALUES (?,?,?)",
            (point, *temperature),
        )


def add_old(src, point, saved):
    """SymCache records stored under point in the older table MR_OLD3."""
    for data in saved:
        rec = decode.parse_record(data)
        src._conns["SITEDB"].execute(
            "INSERT INTO MR_OLD3 VALUES (?,?,?,?)",
            (point, rec.assignment, rec.measured_at.isoformat(" "), data),
        )


def form(items=ITEMS, day_from=None, day_to=None, limits="{}"):
    f = {
        "db": ["SITEDB"],
        "machine": ["A-0001"],
        "item": list(items),
        "period": ["range" if day_from else "latest"],
        "th_all": ['{"": %s}' % limits],
    }
    return dict(f, date_from=[day_from], date_to=[day_to]) if day_from else f
