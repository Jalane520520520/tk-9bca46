import tempfile
import unittest
from pathlib import Path

from spm_report import web_form, web_main_page, web_state
from spm_report.render_word import find_picture
from spm_report.report_request import Period
from tests import real_export
from tests.skeleton_support import tiny_png


class Oct10EveningTest(unittest.TestCase):
    def _web(self):
        from spm_report import web, web_state
        from spm_report.config import load_settings
        from spm_report.sources import make_source

        web_state.STATE["settings"] = load_settings()
        web_state.STATE["source"] = make_source(
            web_state.STATE["settings"], "csv"
        )
        return web

    def test_technique_names_come_from_database(self):
        self._web()
        src = web_state.STATE["source"]
        names = src.techniques("BONM")
        self.assertEqual(names[2], "1000 Hz, 1600 线数，振动速度")
        self.assertEqual(sorted(names), [1, 2, 3, 4])
        page = web_main_page.main_page(("admin", "admin")).decode("utf-8")
        for n in names.values():
            self.assertIn(n, page)
        self.assertIn("<b>冲击脉冲</b>", page)
        src.tech = [
            dict(r, TechName="改过的名字") if r["AssInt"] == "1" else r
            for r in src.tech
        ]
        src.tech.append({"AssInt": "9", "TechName": "现场新加的技术"})
        page = web_main_page.main_page(("admin", "admin")).decode("utf-8")
        self.assertRegex(
            page,
            "<b>冲击脉冲</b> <span>（6 项）</span> <small[^>]*>[^<]*改过的名字",
        )
        self.assertIn("现场新加的技术", page)

    def test_picture_box_fixed_and_common_formats(self):
        import dataclasses
        import shutil
        import subprocess

        from docx import Document
        from docx.shared import Cm
        from PIL import Image

        from spm_report.config import load_report
        from spm_report.render_layout import BOX_H, BOX_W
        from spm_report.render_report import build_report
        from spm_report.render_word import PICTURE_EXTS
        from spm_report.sources.csvdump import CsvSource

        self.assertTrue(
            {".png", ".jpg", ".jpeg", ".bmp", ".gif", ".tif", ".tiff"}
            <= set(PICTURE_EXTS)
        )
        if not shutil.which("sips"):
            self.skipTest("换图片格式要用 macOS 的 sips")
        s = CsvSource()
        m = [x for x in s.list_machines("BONM") if x.no == "YM-7001"][0]
        done = 0
        with tempfile.TemporaryDirectory() as d:
            for shape, (w, h) in {
                "tall": (300, 900),
                "wide": (1600, 300),
            }.items():
                for fmt, ext in [
                    ("png", ".png"),
                    ("jpeg", ".jpg"),
                    ("bmp", ".bmp"),
                    ("gif", ".gif"),
                    ("tiff", ".tif"),
                ]:
                    folder = Path(d) / f"{shape}_{fmt}"
                    folder.mkdir()
                    src = folder / "src.png"
                    Image.new("RGB", (w, h), (120, 160, 200)).save(src)
                    subprocess.run(
                        [
                            "sips",
                            "-s",
                            "format",
                            fmt,
                            str(src),
                            "--out",
                            str(folder / f"YM-7001{ext}"),
                        ],
                        check=True,
                        capture_output=True,
                    )
                    src.unlink()
                    cfg = dataclasses.replace(load_report(), picture_dir=folder)
                    doc = Document(
                        str(
                            build_report(
                                [(m, s.readings("BONM", m))],
                                cfg,
                                folder / "r.docx",
                            )
                        )
                    )
                    self.assertEqual(len(doc.inline_shapes), 1, (shape, fmt))
                    pic = doc.inline_shapes[0]
                    self.assertLessEqual(pic.width, Cm(BOX_W) + 1)
                    self.assertLessEqual(pic.height, Cm(BOX_H) + 1)
                    pf = (
                        doc.tables[0]
                        .rows[0]
                        .cells[0]
                        .paragraphs[0]
                        .paragraph_format
                    )
                    total = pic.height + pf.space_before + pf.space_after
                    self.assertAlmostEqual(
                        total / Cm(1), BOX_H, places=2, msg=(shape, fmt)
                    )
                    done += 1
        self.assertEqual(done, 10)


class Oct11DesignsTest(unittest.TestCase):
    def _web(self):
        from spm_report import web, web_state
        from spm_report.config import load_settings
        from spm_report.sources import make_source

        web_state.STATE["settings"] = load_settings()
        web_state.STATE["source"] = make_source(
            web_state.STATE["settings"], "csv"
        )
        return web

    def test_time_switch_filters_by_minute(self):
        import datetime as dt

        self._web()
        s = web_state.STATE["source"]
        m = [x for x in s.list_machines("BONM") if x.no == "YM-7001"][0]

        def times(rd):
            return sorted({r.measured_at for r in rd if r.measured_at})

        day = dt.date(2000, 1, 3)
        whole = times(
            web_form.in_period(s.readings("BONM", m), Period(day, day))
        )
        self.assertIn(11, {t.hour for t in whole})
        part = times(
            web_form.in_period(
                s.readings("BONM", m),
                Period(day, day, dt.time(9, 49), dt.time(9, 49)),
            )
        )
        self.assertTrue(part)
        self.assertEqual({(t.hour, t.minute) for t in part}, {(9, 49)})
        self.assertLess(len(part), len(whole))
        form = {
            "db": ["BONM"],
            "machine": ["YM-7001"],
            "item": ["HDm"],
            "period": ["range"],
            "date_from": ["2000-01-03"],
            "date_to": ["2000-01-03"],
            "time_from": ["09:49"],
            "time_to": ["09:49"],
        }
        off, _ = web_form.selection(form)
        on, _ = web_form.selection(dict(form, with_time=["1"]))
        self.assertEqual(times(off.devices[0][1]), whole)
        self.assertEqual(times(on.devices[0][1]), part)
        bad, why = web_form.selection(
            dict(form, with_time=["1"], time_from=["10:00"])
        )
        self.assertIsNone(bad)
        self.assertIn("开始时间", why)
        same, _ = web_form.selection(
            dict(form, with_time=["1"], time_from=["949"], time_to=["9:49"])
        )
        self.assertEqual(times(same.devices[0][1]), part)
        bad, why = web_form.selection(
            dict(form, with_time=["1"], time_to=["25:61"])
        )
        self.assertIsNone(bad)
        self.assertIn("24 小时制", why)

    def test_window_has_switch_thumbs_and_groups(self):
        import dataclasses

        self._web()
        page = web_main_page.main_page(("admin", "admin")).decode("utf-8")
        self.assertIn("name=with_time", page)
        self.assertIn("name=time_from", page)
        self.assertNotIn(
            "type=time", page
        )  # 浏览器的时间框会按电脑语言显示上午/下午（用户 11-26：只要 24 小时）
        self.assertNotIn("flatpickr", page)
        self.assertIn("imask", page.lower())
        self.assertIn(
            "IMask(element, {", page
        )  # 官方 guide 的调用法（全局 IMask 就是函数，没有 IMask.default）
        self.assertIn("mask: 'HH:MM'", page)
        self.assertIn("from: 0, to: 23, maxLength: 2", page)
        self.assertIn("from: 0, to: 59, maxLength: 2", page)
        self.assertNotIn("href=/pictures", page)
        self.assertEqual(
            page.count("class='thumb"),
            len(web_state.STATE["source"].list_machines("BONM")),
        )
        self.assertNotIn("<div class=grp>", page)
        src = web_state.STATE["source"]
        real = src.list_machines
        src.list_machines = lambda db: [
            dataclasses.replace(m, group="甲装置" if i < 2 else "乙装置")
            for i, m in enumerate(real(db))
        ]
        try:
            page = web_main_page.main_page(("admin", "admin")).decode("utf-8")
        finally:
            del src.list_machines
        self.assertEqual(page.count("<div class=grp>"), 2)
        self.assertLess(page.index("甲装置"), page.index("YM-7001"))
        self.assertLess(page.index("YM-7001A"), page.index("乙装置"))

    def test_picture_uploaded_from_the_window(self):
        import dataclasses
        import http.client
        import json
        import threading
        import urllib.parse

        from spm_report import (
            auth,
            config,
            web,
            web_state,
        )

        with tempfile.TemporaryDirectory() as d:
            auth.USERS_PATH = Path(d) / "users.json"
            auth.set_password("admin", "pw-123456", role="admin")
            web.Handler.open_after = False
            orig_load = config.load_report
            config.load_report = lambda: dataclasses.replace(
                orig_load(), picture_dir=Path(d) / "pics"
            )
            httpd = web.serve("csv", port=0, open_browser=False)
            port = httpd.server_address[1]
            threading.Thread(target=httpd.serve_forever, daemon=True).start()
            try:

                def req(method, path, body=None, headers=None):
                    c = http.client.HTTPConnection("127.0.0.1", port)
                    c.request(method, path, body, headers or {})
                    r = c.getresponse()
                    return (
                        r.status,
                        (r.getheader("Set-Cookie") or "").split(";")[0],
                        r.read().decode("utf-8"),
                    )

                _, ck, home = req(
                    "POST",
                    "/login",
                    urllib.parse.urlencode(
                        {"user": "admin", "password": "pw-123456"}
                    ),
                    {"Content-Type": "application/x-www-form-urlencoded"},
                )
                self.assertIn("data-no='YM-7001' title=选测点图>＋</em>", home)
                b = "----x"
                db = web_state.STATE["source"].list_databases()[0]
                body = (
                    (
                        f'--{b}\r\nContent-Disposition: form-data; name="db"\r\n\r\n{db}\r\n'
                        f'--{b}\r\nContent-Disposition: form-data; name="machine"\r\n\r\nYM-7001\r\n'
                        f'--{b}\r\nContent-Disposition: form-data; name="picture"; filename="a.png"\r\n'
                        f"Content-Type: image/png\r\n\r\n"
                    ).encode()
                    + tiny_png()
                    + f"\r\n--{b}--\r\n".encode()
                )
                hd = {
                    "Content-Type": f"multipart/form-data; boundary={b}",
                    "Cookie": ck,
                    "X-Inline": "1",
                }
                _, _, h = req("POST", "/pictures/upload", body, hd)
                self.assertEqual(
                    json.loads(h),
                    {
                        "ok": True,
                        "text": "YM-7001 的测点图已保存",
                        "show": True,
                    },
                )
                self.assertEqual(
                    find_picture(Path(d) / "pics", "YM-7001", db).read_bytes(),
                    tiny_png(),
                )
                _, _, h = req(
                    "POST",
                    "/pictures/upload",
                    body.replace(tiny_png(), b"not an image"),
                    hd,
                )
                self.assertEqual(json.loads(h)["ok"], False)
                _, _, home = req("GET", "/", None, {"Cookie": ck})
                self.assertIn("class='thumb has' data-no='YM-7001'", home)
            finally:
                httpd.shutdown()
                config.load_report = orig_load
                auth.USERS_PATH = auth.ROOT / "users.json"

    def test_picture_for_device_in_second_database(self):
        import dataclasses
        import http.client
        import json
        import threading
        import urllib.parse

        from spm_report import (
            auth,
            config,
            web,
            web_state,
        )

        with tempfile.TemporaryDirectory() as d:
            auth.USERS_PATH = Path(d) / "users.json"
            auth.set_password("admin", "pw-123456", role="admin")
            web.Handler.open_after = False
            orig_load = config.load_report
            config.load_report = lambda: dataclasses.replace(
                orig_load(), picture_dir=Path(d) / "pics"
            )
            httpd = web.serve("csv", port=0, open_browser=False)
            # BONM is listed second, and only BONM has this Machine (SECOND calls it real_export.RENAMED)
            only_in_bonm = real_export.ONLY_IN_DATABASE
            source = real_export.Databases(Path(d))
            source.names = [real_export.SECOND, real_export.DATABASE]
            web_state.STATE["source"] = source
            port = httpd.server_address[1]
            threading.Thread(target=httpd.serve_forever, daemon=True).start()
            try:

                def req(method, path, body=None, headers=None):
                    c = http.client.HTTPConnection("127.0.0.1", port)
                    c.request(method, path, body, headers or {})
                    r = c.getresponse()
                    return (
                        r.status,
                        (r.getheader("Set-Cookie") or "").split(";")[0],
                        r.read(),
                    )

                _, ck, home = req(
                    "POST",
                    "/login",
                    urllib.parse.urlencode(
                        {"user": "admin", "password": "pw-123456"}
                    ),
                    {"Content-Type": "application/x-www-form-urlencoded"},
                )
                self.assertEqual(
                    web_state.STATE["source"].list_databases()[1],
                    real_export.DATABASE,
                )
                self.assertIn("accept='image/*'", home.decode("utf-8"))
                b = "----x"
                body = (
                    (
                        f'--{b}\r\nContent-Disposition: form-data; name="machine"\r\n\r\n{only_in_bonm}\r\n'
                        f'--{b}\r\nContent-Disposition: form-data; name="picture"; filename="a.png"\r\n'
                        f"Content-Type: image/png\r\n\r\n"
                    ).encode()
                    + tiny_png()
                    + f"\r\n--{b}--\r\n".encode()
                )
                hd = {
                    "Content-Type": f"multipart/form-data; boundary={b}",
                    "Cookie": ck,
                    "X-Inline": "1",
                }
                _, _, h = req("POST", "/pictures/upload", body, hd)
                self.assertEqual(
                    json.loads(h),
                    {
                        "ok": True,
                        "text": f"{only_in_bonm} 的测点图已保存",
                        "show": True,
                    },
                )
                st, _, img = req(
                    "GET", f"/picture?m={only_in_bonm}", None, {"Cookie": ck}
                )
                self.assertEqual((st, img), (200, tiny_png()))
            finally:
                httpd.shutdown()
                config.load_report = orig_load
                auth.USERS_PATH = auth.ROOT / "users.json"


if __name__ == "__main__":
    unittest.main()
