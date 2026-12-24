"""Uploading a Machine's picture while another Database of the server cannot be read.

Data: the Client's real Databases (tests/real_export.py): BONM, the recorded export, and SITEDB,
the same rows with D-00001 called D-00002. SITEDB is made unreadable the way a lost connection
shows: list_machines raises the app's DbError.
"""

import http.client
import json
import struct
import sys
import tempfile
import unittest
import zlib
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from spm_report import web_dbchoice
from spm_report.render_word import find_picture
from spm_report.sources.sql import DbError
from tests.live_app import LiveApp
from tests.real_export import DATABASE, MACHINE, RENAMED, SECOND, Databases
from tests.web_support import png


def _chunk(kind, data):
    return (
        struct.pack(">I", len(data))
        + kind
        + data
        + struct.pack(">I", zlib.crc32(kind + data))
    )


PNG = (
    b"\x89PNG\r\n\x1a\n"
    + _chunk(b"IHDR", struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0))
    + _chunk(b"IDAT", zlib.compress(b"\x00\x00\x00\x00"))
    + _chunk(b"IEND", b"")
)


def second_unreadable(folder) -> Databases:
    """Both real Databases, with SECOND failing the way a lost connection does."""
    databases = Databases(folder)
    readable = databases.list_machines

    def list_machines(database):
        if database == SECOND:
            raise DbError("中途连不上主机，请检查网络后重试")
        return readable(database)

    databases.list_machines = list_machines
    return databases


class HasMachineTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.src = second_unreadable(Path(tmp.name))

    def test_broken_database_does_not_hide_a_known_machine(self):
        self.assertTrue(web_dbchoice._has_machine(self.src, MACHINE, DATABASE))
        self.assertTrue(web_dbchoice._has_machine(self.src, MACHINE))

    def test_a_machine_only_in_the_broken_database_is_not_found(self):
        self.assertFalse(web_dbchoice._has_machine(self.src, RENAMED, DATABASE))
        self.assertFalse(web_dbchoice._has_machine(self.src, RENAMED))

    def test_unknown_machine_is_false_not_an_error(self):
        self.assertFalse(web_dbchoice._has_machine(self.src, "NOPE", DATABASE))

    def test_unsafe_name_is_refused(self):
        self.assertFalse(
            web_dbchoice._has_machine(self.src, "../etc/passwd", DATABASE)
        )


def damaged_jpeg() -> bytes:
    """A real phone-style JPEG (with a turn flag) cut short, as a broken copy arrives:
    its header reads fine, its picture does not."""
    import io

    from PIL import Image

    out = io.BytesIO()
    exif = Image.Exif()
    exif[0x0112] = 6
    Image.effect_noise((64, 48), 60).convert("RGB").save(out, "JPEG", exif=exif)
    return out.getvalue()[: len(out.getvalue()) // 2]


class Uploads(LiveApp):
    """The app over both real Databases; `_upload` sends a picture as the Admin's page does."""

    def make_source(self, folder):
        return Databases(folder)

    def setUp(self):
        super().setUp()
        self.pics = self.d / "pics"

    def _upload(self, machine, db, data=PNG):
        b = "----spmtest"
        body = (
            (
                f'--{b}\r\nContent-Disposition: form-data; name="machine"\r\n\r\n{machine}\r\n'
                f'--{b}\r\nContent-Disposition: form-data; name="db"\r\n\r\n{db}\r\n'
                f'--{b}\r\nContent-Disposition: form-data; name="picture"; filename="a.png"\r\n'
                f"Content-Type: image/png\r\n\r\n"
            ).encode()
            + data
            + f"\r\n--{b}--\r\n".encode()
        )
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=30)
        c.request(
            "POST",
            "/pictures/upload",
            body,
            {
                "Content-Type": f"multipart/form-data; boundary={b}",
                "X-Inline": "1",
                "Cookie": self.cookie["admin"],
            },
        )
        r = c.getresponse()
        out = r.status, r.read()
        c.close()
        return out


class UploadPerDatabaseTest(Uploads):
    def test_a_picture_is_kept_in_the_database_it_was_uploaded_in(self):
        st, raw = self._upload(MACHINE, SECOND)
        self.assertEqual(json.loads(raw)["ok"], True)
        self.assertEqual(
            find_picture(self.pics, MACHINE, SECOND).read_bytes(), PNG
        )
        self.assertIsNone(find_picture(self.pics, MACHINE, DATABASE))

    def test_a_machine_of_the_other_database_keeps_its_picture_there(self):
        self._upload(RENAMED, DATABASE)
        self.assertEqual(
            find_picture(self.pics, RENAMED, SECOND).read_bytes(), PNG
        )
        self.assertIsNone(find_picture(self.pics, RENAMED, DATABASE))

    def test_the_same_machine_has_its_own_picture_in_each_database(self):
        wider = png(2, 1)
        self._upload(MACHINE, DATABASE)
        self._upload(MACHINE, SECOND, data=wider)
        self.assertEqual(
            find_picture(self.pics, MACHINE, DATABASE).read_bytes(), PNG
        )
        self.assertEqual(
            find_picture(self.pics, MACHINE, SECOND).read_bytes(), wider
        )


class UploadHttpTest(Uploads):
    def make_source(self, folder):
        return second_unreadable(folder)

    def test_upload_works_while_another_database_is_unreachable(self):
        st, raw = self._upload(MACHINE, DATABASE)
        self.assertEqual(st, 200)
        self.assertEqual(json.loads(raw)["ok"], True)
        self.assertEqual(
            find_picture(self.pics, MACHINE, DATABASE).read_bytes(), PNG
        )

    def test_unknown_machine_gets_json_reason(self):
        st, raw = self._upload("NOPE", DATABASE)
        self.assertEqual(json.loads(raw)["text"], "未找到该设备")

    def test_a_machine_of_the_unreachable_database_gets_json_reason(self):
        st, raw = self._upload(RENAMED, SECOND)
        self.assertEqual(json.loads(raw)["ok"], False)
        self.assertIsNone(find_picture(self.pics, RENAMED, SECOND))

    def test_database_down_gets_json_reason_not_a_page(self):
        with mock.patch.object(
            self.src,
            "list_databases",
            side_effect=DbError("连不上主机 10.0.0.5,1433"),
        ):
            st, raw = self._upload(MACHINE, DATABASE)
        self.assertIn("无法连接到数据库", json.loads(raw)["text"])

    def test_a_damaged_photo_is_refused_when_it_is_uploaded(self):
        st, raw = self._upload(MACHINE, DATABASE, data=damaged_jpeg())
        got = json.loads(raw)
        self.assertEqual(
            (got["ok"], got["text"]), (False, "该图片已损坏，请重新选择")
        )
        self.assertIsNone(find_picture(self.pics, MACHINE, DATABASE))

    def test_a_damaged_photo_leaves_the_last_good_one(self):
        self._upload(MACHINE, DATABASE)
        self._upload(MACHINE, DATABASE, data=damaged_jpeg())
        self.assertEqual(
            find_picture(self.pics, MACHINE, DATABASE).read_bytes(), PNG
        )

    def test_unsafe_machine_name_writes_nothing(self):
        st, raw = self._upload("../evil", DATABASE)
        self.assertEqual(json.loads(raw)["ok"], False)
        self.assertFalse((self.d / "evil.png").exists())


if __name__ == "__main__":
    unittest.main()
