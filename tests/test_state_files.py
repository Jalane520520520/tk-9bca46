"""Ticket 50: a damaged saved-state file never stops the page from opening.

Each of the 6 state files gets 3 kinds of damage (18 cases). The app is started
for real, the admin logs in over HTTP and opens the main page:
- garbage bytes and a GBK-encoded file: the page still opens (HTTP 200), names
  the file, says defaults are in use, and keeps the damaged file as <name>.bad;
- a UTF-8 BOM in front of good content (what Notepad saves): the file is read
  as it is, its values show, and nothing is called damaged.
"""

import http.client
import os
import tempfile
import threading
import unittest
import urllib.parse
from pathlib import Path
from unittest import mock

from spm_report import auth, config, quick, state_files, ui_settings, web
from spm_report.sources.mock import MockSource

PW = "pw-123456"
DB = MockSource().list_databases()[0]
GARBAGE = b"\x00\xff\xfe{[ garbage \x81\x82 ]"
BOM = b"\xef\xbb\xbf"


def good_texts(d: Path) -> dict:
    """Good content for each file. Each has Chinese text, so its GBK bytes are not UTF-8."""
    return {
        "ui_settings.json": '{"thresholds": {"速度 RMS": {"正常": 1.25}}}',
        "quick_reports.json": '[{"name": "卡片一号", "m": ["M-1"]}]',
        "last_selection.json": f'{{"admin": {{"db": ["{DB}"], "time_from": ["07:41"], "备注": "上次"}}}}',
        "settings.ini": "[数据源]\n类型 = none\n输出文件夹 = {}\n".format(
            (d / "设置输出").as_posix()
        ),
        "report.ini": "[报告]\n标题 = 本厂报告表头\n",
        "users.json": '{"users": {"管理员": {"role": "admin"}}}',
    }


# What the page shows when the file was read (the BOM case).
SHOWN = {
    "ui_settings.json": "value='1.25'",
    "quick_reports.json": "卡片一号",
    "last_selection.json": "value='07:41'",
    "settings.ini": "设置输出",
    "report.ini": "本厂报告表头",
    "users.json": "<form class=side",  # logged in: the main page itself
}


class DamagedStateFile(unittest.TestCase):
    def setUp(self):
        self.d = d = Path(tempfile.mkdtemp())
        (d / "state").mkdir()
        (d / "docs").mkdir()
        for obj, name, value in (
            (config, "ROOT", d),
            (config, "documents_dir", lambda: d / "docs"),
            (web, "load_settings", config.load_settings),  # the real one
            (auth, "USERS_PATH", d / "users.json"),
            (ui_settings, "PATH", d / "ui_settings.json"),
            (ui_settings, "REPORT_DB_PATH", d / "report_db.json"),
            (quick, "PATH", d / "quick_reports.json"),
            (quick, "LAST_PATH", d / "last_selection.json"),
            (web.Handler, "open_after", False),
            (web.Handler, "print_after", False),
        ):
            p = mock.patch.object(obj, name, value)
            p.start()
            self.addCleanup(p.stop)
        env = mock.patch.dict(os.environ, {"SPM_STATE_DIR": str(d / "state")})
        env.start()
        self.addCleanup(env.stop)
        for k in ("ProgramData", "LOCALAPPDATA"):
            os.environ.pop(k, None)
        self.good = good_texts(d)
        for name, text in self.good.items():
            if name != "users.json":
                (d / name).write_text(text, "utf-8")
        auth.set_password("admin", PW, role="admin")  # users.json and its copy

    def start(self):
        self.httpd = web.serve.real("mock", port=0, open_browser=False)
        self.port = self.httpd.server_address[1]
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()
        self.addCleanup(self.httpd.server_close)
        self.addCleanup(self.httpd.shutdown)

    def req(self, method, path, form=None, cookie=""):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=30)
        body = urllib.parse.urlencode(form or {}, doseq=True)
        headers = {"Content-Type": "application/x-www-form-urlencoded"}
        if cookie:
            headers["Cookie"] = cookie
        c.request(method, path, body if form is not None else None, headers)
        r = c.getresponse()
        out = (r.status, r.getheader("Set-Cookie") or "", r.read().decode())
        c.close()
        return out

    def open_main_page(self):
        """Start, show the login page, log in as admin, open the main page."""
        self.start()
        status, _, login = self.req("GET", "/")
        self.assertEqual(status, 200, login[:300])
        _, cookie, _ = self.req(
            "POST", "/login", {"user": "admin", "password": PW}
        )
        self.assertTrue(cookie, "admin could not log in")
        status, _, body = self.req("GET", "/", cookie=cookie.split(";")[0])
        self.assertEqual(status, 200, body[:300])
        self.assertTrue("<form class=side" in body, "not the main page")
        return login, body

    def damaged(self, name: str, raw: bytes):
        path = self.d / name
        path.write_bytes(raw)
        login, body = self.open_main_page()
        page = login + body if name == "users.json" else body
        self.assertTrue(
            f"{name}.bad" in page, "the page does not name the file"
        )
        self.assertTrue(
            "默认" in page, "the page does not say defaults are in use"
        )
        bad = self.d / f"{name}.bad"
        self.assertTrue(bad.exists(), f"{bad.name} was not kept")
        self.assertEqual(bad.read_bytes(), raw)
        self.assertFalse(
            path.exists() and path.read_bytes() == raw,
            "the damaged file is still in place",
        )

    def bom(self, name: str):
        if name == "users.json":  # read it, not the copy elsewhere
            for f in (self.d / "state").rglob("*"):
                if f.is_file():
                    f.unlink()
            text = (self.d / name).read_text("utf-8")
        else:
            text = self.good[name]
        (self.d / name).write_bytes(BOM + text.encode("utf-8"))
        _, body = self.open_main_page()
        self.assertTrue(SHOWN[name] in body, "the file's values were not used")
        self.assertFalse(
            f"{name}.bad" in body, "the page calls a good file damaged"
        )
        self.assertFalse((self.d / f"{name}.bad").exists())


def _case(name, kind):
    def test(self):
        if kind == "bom":
            self.bom(name)
        elif kind == "gbk":
            self.damaged(name, self.good[name].encode("gbk"))
        else:
            self.damaged(name, GARBAGE)

    return test


for _name in good_texts(Path(".")):
    for _kind in ("garbage", "gbk", "bom"):
        _attr = "test_{}_{}".format(_name.replace(".", "_"), _kind)
        setattr(DamagedStateFile, _attr, _case(_name, _kind))


class SaysSavedOnlyWhenSaved(unittest.TestCase):
    """「已保存为 .bad」 only after the rename happened (review of ticket 50)."""

    def setUp(self):
        self.d = Path(tempfile.mkdtemp())
        state_files.forget()
        self.addCleanup(state_files.forget)

    def test_a_bom_settings_file_with_broken_text_is_set_aside(self):
        ini = self.d / "settings.ini"
        ini.write_bytes(BOM + "类型 = sql 没有小节\n".encode())
        config.load_settings(ini)
        self.assertTrue((self.d / "settings.ini.bad").exists())
        self.assertFalse(ini.exists())
        self.assertIn(
            "原文件已保存为 settings.ini.bad", " ".join(state_files.notices())
        )

    def test_a_file_changed_since_it_was_read_is_left_and_not_called_saved(
        self,
    ):
        f = self.d / "ui_settings.json"
        f.write_bytes(b"{}")
        state_files.set_aside(f, GARBAGE)
        self.assertTrue(f.exists())
        self.assertFalse((self.d / "ui_settings.json.bad").exists())
        self.assertEqual(state_files.notices(), [])

    def test_a_damaged_report_db_file_is_set_aside_and_named(self):
        f = self.d / "report_db.json"
        f.write_bytes(GARBAGE)
        with mock.patch.object(ui_settings, "REPORT_DB_PATH", f):
            self.assertEqual(ui_settings.operators_db_choice(), "")
        self.assertTrue((self.d / "report_db.json.bad").exists())
        self.assertIn("report_db.json 已损坏", " ".join(state_files.notices()))


class NoticesStayInTheirTest(unittest.TestCase):
    """A damaged-file notice one test leaves must not show on a later test's pages:
    CI runs tests in parallel parts, so their order changes (ticket 61)."""

    def test_1_a_test_leaves_a_notice_behind(self):
        state_files.DAMAGED["accounts.json"] = "accounts.json 已损坏"

    def test_2_the_next_test_starts_without_it(self):
        self.assertEqual(state_files.notices(), [])


if __name__ == "__main__":
    unittest.main()
