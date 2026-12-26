import datetime
import struct
import sys
import tempfile
import unittest
import zlib
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from spm_report import (
    config,
    quick,
    ui_settings,
    web_form,
    web_preview,
    web_report,
    web_state,
)
from spm_report.config import ReportConfig, Settings
from spm_report.model import Machine, Reading
from spm_report.sources.sql import DbError

D = datetime.datetime


def clock():
    """The real time, for tests that call what the handler is given a clock for."""
    return datetime.datetime.now()


def make_report(user, f, now=None):
    """Make the Report a form asks for, as the page's 生成 button does (without saving
    the Admin's settings; that is the route's own step)."""
    return web_report.make_report(
        user, web_form.read_request(f), now or clock()
    )


def preview_data(f, now=None, trial=False):
    return web_preview.preview_data(
        web_form.read_request(f), now or clock(), trial=trial
    )


def png(w, h):
    raw = b"".join(b"\x00" + b"\xff\x00\x00" * w for _ in range(h))

    def chunk(kind, data):
        body = struct.pack(">I", len(data)) + kind + data
        return body + struct.pack(">I", zlib.crc32(kind + data))

    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
        + chunk(b"IDAT", zlib.compress(raw))
        + chunk(b"IEND", b"")
    )


def vel(value, at, point="P1", name="驱动端"):
    return Reading(point, name, "速度 RMS", value, "mm/sec", at)


VELOCITY = [
    {
        "kind": 2,
        "assignment": 2,
        "name": "振动速度",
        "reason": "",
        "values": [
            {
                "key": "k1",
                "label": "速度 RMS",
                "unit": "mm/sec",
                "supported": True,
                "reason": "",
            }
        ],
    }
]


class Src:
    def __init__(self, catalog=None, readings=None, machines=None, bad=()):
        self.machines = machines or {
            "db1": [
                Machine("1", "M-1", "泵一"),
                Machine("2", "M-2", "泵二", "一号站"),
            ],
            "db2": [Machine("9", "M-9", "别库")],
        }
        self.by_no = (
            readings
            if readings is not None
            else {
                "M-1": [
                    vel(3.5, D(2026, 11, 20, 9, 30)),
                    vel(4.0, D(2026, 11, 25, 9, 30)),
                ],
                "M-2": [vel(1.0, D(2026, 11, 25, 9, 30))],
                "M-9": [vel(1.0, D(2026, 11, 25, 9, 30))],
            }
        )
        self.catalog = VELOCITY if catalog is None else catalog
        self.bad = set(bad)
        self.asked = []

    def list_databases(self):
        return list(self.machines)

    def list_machines(self, db):
        self.asked.append(db)
        if db in self.bad:
            raise DbError("没有权限")
        return self.machines[db]

    def readings(self, db, m):
        return self.by_no.get(m.no, [])

    def measurement_catalog(self, db):
        return self.catalog


# 新装没有报警值（ticket 48）；要用报警值的测试先像管理员一样存一份
ADMIN_LIMITS = {"速度 RMS": {"正常": 2.8, "预警": 4.5, "停机": 7.2}}


def save_admin_limits(limits=None):
    ui = ui_settings.load()
    ui["thresholds"].update(limits or ADMIN_LIMITS)
    ui_settings.save(ui)


def F(db="db1", machine=("M-1",), item=("速度 RMS",), **extra):
    f = {"db": [db], "machine": list(machine), "item": list(item)}
    for k, v in extra.items():
        f[k] = v if isinstance(v, list) else [v]
    return f


class Web(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        (self.tmp / "pics").mkdir()
        self.src = Src()
        old = dict(web_state.STATE)
        web_state.STATE["source"] = self.src
        web_state.STATE["settings"] = Settings(output_dir=self.tmp / "out")
        web_state.STATE.pop("made", None)
        self.addCleanup(
            lambda: (web_state.STATE.clear(), web_state.STATE.update(old))
        )
        for p in (
            mock.patch.object(ui_settings, "PATH", self.tmp / "ui.json"),
            mock.patch.object(
                config,
                "load_report",
                lambda: ReportConfig(picture_dir=self.tmp / "pics"),
            ),
            mock.patch.object(quick, "last", lambda name: {}),
        ):
            p.start()
            self.addCleanup(p.stop)
