import http.client
import json
import struct
import sys
import tempfile
import threading
import unittest
import zlib
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from spm_report import auth, config, web, web_dbchoice
from spm_report.config import ReportConfig
from spm_report.render_word import find_picture
from spm_report.sources import mock as mock_source
from spm_report.sources.sql import DbError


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


class HasMachineTest(unittest.TestCase):
    def setUp(self):
        good = {"BONM": [mock_source.Machine("YM-7001", "YM-7001", "1#引风机")]}
        broken = {"SVM022", "onlytest"}
        patches = [
            mock.patch.object(
                mock_source.MockSource,
                "list_databases",
                side_effect=lambda: ["BONM", "SVM022", "onlytest"],
            ),
            mock.patch.object(
                mock_source.MockSource,
                "list_machines",
                lambda self, db: (
                    (_ for _ in ()).throw(DbError("中途连不上主机"))
                    if db in broken
                    else good.get(db, [])
                ),
            ),
        ]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)
        self.src = mock_source.MockSource()

    def test_broken_database_does_not_hide_a_known_machine(self):
        self.assertTrue(web_dbchoice._has_machine(self.src, "YM-7001", "BONM"))
        self.assertTrue(web_dbchoice._has_machine(self.src, "YM-7001"))

    def test_unknown_machine_is_false_not_an_error(self):
        self.assertFalse(web_dbchoice._has_machine(self.src, "NOPE", "BONM"))

    def test_unsafe_name_is_refused(self):
        self.assertFalse(
            web_dbchoice._has_machine(self.src, "../etc/passwd", "BONM")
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


class UploadHttpTest(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp())
        auth.USERS_PATH = self.d / "users.json"
        auth.set_password("admin", "pw-123456", role="admin")
        web.Handler.open_after = False
        self.pics = self.d / "pictures"
        real_load = config.load_report
        config.load_report = lambda: ReportConfig(picture_dir=self.pics)
        self.addCleanup(setattr, config, "load_report", real_load)
        for name, fn in (
            ("list_databases", lambda self: ["BONM", "CNTV", "SVM022"]),
            ("list_machines", self._machines),
        ):
            p = mock.patch.object(mock_source.MockSource, name, fn)
            p.start()
            self.addCleanup(p.stop)
        self.httpd = web.serve("mock", port=0, open_browser=False)
        self.port = self.httpd.server_address[1]
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()
        self.addCleanup(self.httpd.shutdown)
        self.ck = self._login()

    @staticmethod
    def _machines(_source, db):
        if db == "SVM022":
            raise DbError("中途连不上主机，请检查网络后重试")
        return mock_source._MACHINES.get(db, [])

    def _login(self):
        c = http.client.HTTPConnection("127.0.0.1", self.port)
        c.request(
            "POST",
            "/login",
            b"user=admin&password=pw-123456",
            {"Content-Type": "application/x-www-form-urlencoded"},
        )
        r = c.getresponse()
        ck = (r.getheader("Set-Cookie") or "").split(";")[0]
        r.read()
        c.close()
        return ck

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
                "Cookie": self.ck,
            },
        )
        r = c.getresponse()
        out = r.status, r.read()
        c.close()
        return out

    def test_upload_works_while_another_database_is_unreachable(self):
        st, raw = self._upload("YM-7001", "BONM")
        self.assertEqual(st, 200)
        self.assertEqual(json.loads(raw)["ok"], True)
        self.assertEqual(
            find_picture(self.pics, "YM-7001", "BONM").read_bytes(), PNG
        )

    def test_unknown_machine_gets_json_reason(self):
        _st, raw = self._upload("NOPE", "BONM")
        self.assertEqual(json.loads(raw)["text"], "未找到该设备")

    def test_database_down_gets_json_reason_not_a_page(self):
        with mock.patch.object(
            mock_source.MockSource,
            "list_databases",
            side_effect=lambda: (_ for _ in ()).throw(
                DbError("连不上主机 10.0.0.5,1433")
            ),
        ):
            _st, raw = self._upload("YM-7001", "BONM")
        self.assertIn("无法连接到数据库", json.loads(raw)["text"])

    def test_a_damaged_photo_is_refused_when_it_is_uploaded(self):
        _st, raw = self._upload("YM-7001", "BONM", data=damaged_jpeg())
        got = json.loads(raw)
        self.assertEqual(
            (got["ok"], got["text"]), (False, "该图片已损坏，请重新选择")
        )
        self.assertIsNone(find_picture(self.pics, "YM-7001", "BONM"))

    def test_a_damaged_photo_leaves_the_last_good_one(self):
        self._upload("YM-7001", "BONM")
        self._upload("YM-7001", "BONM", data=damaged_jpeg())
        self.assertEqual(
            find_picture(self.pics, "YM-7001", "BONM").read_bytes(), PNG
        )

    def test_unsafe_machine_name_writes_nothing(self):
        _st, raw = self._upload("../evil", "BONM")
        self.assertEqual(json.loads(raw)["ok"], False)
        self.assertFalse((self.d / "evil.png").exists())


if __name__ == "__main__":
    unittest.main()
