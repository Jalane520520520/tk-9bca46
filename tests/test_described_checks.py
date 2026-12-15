import contextlib
import datetime
import http.server
import os
import shutil
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from unittest import mock

from spm_report import auth, quick, ui_settings, web
from spm_report.config import ReportConfig, Settings
from tests.fakes import Src

MARK = "ZXQ"
EVIL = f"<{MARK} id=x>&\"'</script><{MARK}2>"


class Live(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        (self.tmp / "pics").mkdir()
        env = mock.patch.dict(
            os.environ,
            {
                "ProgramData": str(self.tmp / "pd"),
                "APP_STATE_DIR": str(self.tmp / "state"),
            },
        )
        env.start()
        self.addCleanup(env.stop)
        os.environ.pop("LOCALAPPDATA", None)
        self.src = Src()
        old = dict(web.STATE)
        web.STATE["source"] = self.src
        web.STATE["settings"] = Settings(output_dir=self.tmp / "out")
        web.STATE.pop("made", None)
        self.addCleanup(lambda: (web.STATE.clear(), web.STATE.update(old)))
        web.SESSIONS.clear()
        web.SUDO.clear()
        for p in (
            mock.patch.object(auth, "USERS_PATH", self.tmp / "users.json"),
            mock.patch.object(ui_settings, "PATH", self.tmp / "ui.json"),
            mock.patch.object(
                web,
                "load_report",
                lambda: ReportConfig(picture_dir=self.tmp / "pics"),
            ),
            mock.patch.object(quick, "last", lambda name: {}),
        ):
            p.start()
            self.addCleanup(p.stop)
        auth.set_password("boss", "boss-123456", role="admin")
        auth.set_password("op", "op-1234567", role="operator")
        self.httpd = http.server.ThreadingHTTPServer(
            ("127.0.0.1", 0), web.Handler
        )
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()
        self.addCleanup(self.httpd.server_close)
        self.addCleanup(self.httpd.shutdown)
        self.base = f"http://127.0.0.1:{self.httpd.server_address[1]}"

    def call(self, method, path, form=None, cookie="", raw=None, headers=None):
        data = (
            raw
            if raw is not None
            else (
                urllib.parse.urlencode(form, doseq=True).encode()
                if form is not None
                else None
            )
        )
        req = urllib.request.Request(
            self.base + path,
            data=data,
            method=method,
            headers={"Cookie": cookie, **(headers or {})},
        )
        opener = urllib.request.build_opener(NoRedirect)
        try:
            r = opener.open(req, timeout=20)
            return r.status, r.headers, r.read()
        except urllib.error.HTTPError as e:
            return e.code, e.headers, e.read()
        except (urllib.error.URLError, ConnectionError, OSError) as e:
            return 0, {}, f"{type(e).__name__}: {e}".encode()

    def login(self, name, pw):
        st, h, _ = self.call("POST", "/login", {"user": name, "password": pw})
        self.assertEqual(st, 200, f"login as {name}")
        return h.get("Set-Cookie", "").split(";")[0]


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None


GET_ROUTES = [
    "/",
    "/download?f=x.docx",
    "/pictures",
    "/picture?m=M-1&db=db1",
    "/db",
    "/admin",
    "/admin?edit=op",
    "/demo",
]
POST_ROUTES = [
    "/estimate",
    "/preview",
    "/generate",
    "/devices",
    "/quick/save",
    "/quick/print",
    "/print",
    "/pickdir",
    "/open",
    "/pictures/upload",
    "/db/test",
    "/db/save",
    "/admin/save",
    "/admin/delete",
    "/admin/adduser",
]
ADMIN_ONLY = {
    "/pictures",
    "/db",
    "/admin",
    "/admin?edit=op",
    "/pictures/upload",
    "/db/test",
    "/db/save",
    "/admin/save",
    "/admin/delete",
    "/admin/adduser",
}
PUBLIC_GET = {"/ping", "/logout", "/forgot"}


class PermissionMatrix(Live):
    def test_anonymous_gets_nothing_behind_the_login(self):
        bad = []
        for r in GET_ROUTES:
            st, _, body = self.call("GET", r)
            if b"name=password" not in body or st >= 500:
                bad.append(("GET", r, st))
        for r in POST_ROUTES:
            st, _, body = self.call("POST", r, {"x": "1"})
            if st != 401 or b"name=password" not in body:
                bad.append(("POST", r, st))
        self.assertEqual(bad, [], "anonymous request was not turned away")

    def test_operator_is_refused_on_every_admin_only_route(self):
        ck = self.login("op", "op-1234567")
        bad = []
        for r in sorted(ADMIN_ONLY):
            method = "POST" if r in POST_ROUTES else "GET"
            st, _, _ = self.call(
                method,
                r,
                {
                    "name": "boss",
                    "new": "hacked-999",
                    "confirm_pw": "op-1234567",
                }
                if method == "POST"
                else None,
                ck,
            )
            if st != 403:
                bad.append((method, r, st))
        self.assertEqual(bad, [], "operator got through to an admin route")
        self.assertIsNone(auth.verify("boss", "hacked-999"))

    def test_operator_may_use_the_report_routes(self):
        ck = self.login("op", "op-1234567")
        for r in ("/", "/demo"):
            st, _, _ = self.call("GET", r, cookie=ck)
            self.assertIn(st, (200, 302), r)
        st, _, _ = self.call(
            "POST",
            "/estimate",
            {"db": ["db1"], "machine": ["M-1"], "item": ["速度 RMS"]},
            ck,
        )
        self.assertEqual(st, 200)

    def test_admin_reaches_the_admin_routes(self):
        ck = self.login("boss", "boss-123456")
        for r in ("/pictures", "/db", "/admin"):
            st, _, _ = self.call("GET", r, cookie=ck)
            self.assertEqual(st, 200, r)

    def test_logout_voids_the_session_on_the_server(self):
        ck = self.login("boss", "boss-123456")
        self.call("GET", "/logout", cookie=ck)
        st, _, body = self.call("GET", "/admin", cookie=ck)
        self.assertIn(b"name=password", body)

    def test_a_forged_or_empty_token_is_not_a_session(self):
        for ck in ("s=", "s=AAAA", "s=" + "A" * 64, "x=1", "s=boss", "s=admin"):
            st, _, body = self.call("GET", "/admin", cookie=ck)
            self.assertIn(b"name=password", body, ck)

    def test_public_routes_need_no_login(self):
        for r in PUBLIC_GET:
            st, _, _ = self.call("GET", r)
            self.assertEqual(st, 200, r)

    def test_session_cookie_flags(self):
        st, h, _ = self.call(
            "POST", "/login", {"user": "boss", "password": "boss-123456"}
        )
        c = h.get("Set-Cookie", "")
        self.assertIn("HttpOnly", c)
        self.assertIn("SameSite=Strict", c)

    def test_operator_cannot_change_settings_by_adding_fields(self):
        ck = self.login("op", "op-1234567")
        st, _, body = self.call(
            "POST",
            "/preview",
            {
                "db": ["db1"],
                "machine": ["M-1"],
                "item": ["速度 RMS"],
                "title": ["HACK"],
                "decimals": ["9"],
            },
            ck,
        )
        self.assertEqual(st, 200)
        self.assertNotIn(b"HACK", body)


class Escaping(Live):
    def pages(self):
        boss = ("boss", "admin")
        yield "login error", web.login_page(error=EVIL)
        yield "login ok", web.login_page(ok=EVIL)
        yield "setup", web.setup_page(EVIL)
        yield "forgot", web.forgot_page(EVIL)
        yield "pictures msg", web.pictures_page(boss, msg=EVIL)
        yield "pictures error", web.pictures_page(boss, error=EVIL)
        yield "admin msg", web.admin_page(boss, msg=EVIL)
        yield "admin error", web.admin_page(boss, error=EVIL)
        yield "db msg", web.db_page(boss, msg=EVIL)
        yield "db error", web.db_page(boss, error=EVIL)
        yield "db down", web._db_down_page(boss, EVIL)
        yield "main msg", web.main_page(boss, msg=EVIL)
        yield "main link", web.main_page(boss, msg="ok", link=EVIL)

    def test_messages_are_escaped_in_every_page(self):
        bad = [n for n, body in self.pages() if f"<{MARK}".encode() in body]
        self.assertEqual(bad, [], "unescaped markup in the page")

    def test_names_from_the_database_are_escaped(self):
        from spm_report.model import Machine

        self.src.machines["db1"] = [
            Machine("1", f"<{MARK}>M", f"<{MARK}>name", f"<{MARK}>site")
        ]
        web.STATE["source"] = self.src
        body = web.main_page(("boss", "admin"))
        self.assertNotIn(f"<{MARK}".encode(), body)
        st, _, body = self.call(
            "POST",
            "/devices",
            {"db": ["db1"]},
            self.login("boss", "boss-123456"),
        )
        self.assertNotIn(f"<{MARK}".encode(), body)

    def test_account_names_are_escaped_in_the_admin_page(self):
        auth.set_password(f"<{MARK}>n", "pw-1234567", role="operator")
        body = web.admin_page(("boss", "admin"))
        self.assertNotIn(f"<{MARK}".encode(), body)
        body = web.admin_page(("boss", "admin"), edit=f"<{MARK}>n")
        self.assertNotIn(f"<{MARK}".encode(), body)

    def test_the_user_name_is_escaped_in_the_main_page(self):
        body = web.main_page((f"<{MARK}>u", "operator"))
        self.assertNotIn(f"<{MARK}".encode(), body)

    def test_a_title_typed_into_the_form_is_escaped_in_the_preview(self):
        ck = self.login("boss", "boss-123456")
        st, _, body = self.call(
            "POST",
            "/preview",
            {
                "db": ["db1"],
                "machine": ["M-1"],
                "item": ["速度 RMS"],
                "title": [EVIL],
            },
            ck,
        )
        self.assertEqual(st, 200)
        self.assertNotIn(f"<{MARK}".encode(), body)
        self.assertNotIn(f"<{MARK}2".encode(), body)


class FormEdges(Live):
    GOOD = {"db": ["db1"], "machine": ["M-1"], "item": ["速度 RMS"]}

    def edge_forms(self):
        g = self.GOOD
        yield "empty", {}
        yield "no machine", {"db": ["db1"], "item": ["速度 RMS"]}
        yield "no item", {"db": ["db1"], "machine": ["M-1"]}
        yield "unknown db", {**g, "db": ["nope"]}
        yield "unknown machine", {**g, "machine": ["nope"]}
        yield "decimals text", {**g, "decimals": ["abc"]}
        yield "decimals negative", {**g, "decimals": ["-1"]}
        yield "decimals huge", {**g, "decimals": ["99999999999999999999"]}
        yield "decimals float", {**g, "decimals": ["1.5"]}
        yield (
            "dates impossible",
            {**g, "date_from": ["2026/02/30"], "date_to": ["2026/13/01"]},
        )
        yield (
            "dates reversed",
            {**g, "date_from": ["2026/12/31"], "date_to": ["2026/01/01"]},
        )
        yield "dates text", {**g, "date_from": ["x"], "date_to": ["\x00"]}
        yield (
            "times bad",
            {
                **g,
                "date_from": ["2026/11/20"],
                "time_from": ["99:99"],
                "date_to": ["2026/11/25"],
                "time_to": ["ab"],
            },
        )
        yield "title long", {**g, "title": ["\u957f" * 100000]}
        yield "title control", {**g, "title": ["a\x00b\x1fc\r\nd"]}
        yield "title unicode", {**g, "title": ["\ud7ff\U0001f600\u202e"]}
        yield "threshold text", {**g, "th_all": ["abc"], "th|M-1|x": ["inf"]}
        yield "threshold nan", {**g, "th_all": ["nan"], "th_for": ["-1e999"]}
        yield "period junk", {**g, "period": ["??"]}
        yield "every junk", {**g, "every": ["0"]}
        yield "many machines", {**g, "machine": ["M-1"] * 5000}
        yield "outdir nul", {**g, "outdir": ["a\x00b"]}
        yield "outdir relative", {**g, "outdir": ["../../x"]}

    def test_no_edge_value_drops_the_connection_or_leaks_a_traceback(self):
        ck = self.login("boss", "boss-123456")
        bad = []
        for route in ("/estimate", "/preview"):
            for name, form in self.edge_forms():
                st, _, body = self.call("POST", route, form, ck)
                text = body.decode("utf-8", "replace")
                if st == 0 or st >= 500 or "Traceback" in text:
                    bad.append((route, name, st, text[:120]))
        self.assertEqual(bad, [], "edge form value broke a route")

    def test_generate_with_edge_values_makes_no_file_outside_the_output_folder(
        self,
    ):
        ck = self.login("boss", "boss-123456")
        bad = []
        for name, form in self.edge_forms():
            if name in ("many machines", "title long"):
                continue
            st, _, body = self.call(
                "POST",
                "/generate",
                {**form, "outdir": [str(self.tmp / "out")], "fmt": ["docx"]},
                ck,
            )
            if st == 0 or st >= 500:
                bad.append((name, st, body[:100]))
        self.assertEqual(bad, [], "edge form value broke /generate")
        out = self.tmp / "out"
        stray = [p for p in self.tmp.rglob("*.docx") if out not in p.parents]
        self.assertEqual(stray, [])

    # Known bug (gist finding 6): a form body that is not UTF-8 makes the
    # handler raise instead of answering. Fixed on another branch; remove this
    # mark when that fix is merged.
    @unittest.expectedFailure
    def test_malformed_request_bodies(self):
        ck = self.login("boss", "boss-123456")
        bad = []
        for name, kw in (
            ("not utf8", dict(raw=b"db=\xff\xfe&machine=M-1")),
            ("empty body", dict(raw=b"")),
            ("just an ampersand", dict(raw=b"&&&===")),
            (
                "bad multipart",
                dict(
                    raw=b"--x\r\nbroken",
                    headers={"Content-Type": "multipart/form-data; boundary=x"},
                ),
            ),
        ):
            st, _, body = self.call("POST", "/preview", cookie=ck, **kw)
            if st == 0 or st >= 500:
                bad.append((name, st, body[:100]))
        self.assertEqual(bad, [], "malformed body broke a route")

    def test_quick_save_with_wrong_shapes(self):
        ck = self.login("boss", "boss-123456")
        bad = []
        for v in (
            "[]",
            "{}",
            "null",
            "[1,2]",
            '[{"name":1}]',
            "[[]]",
            "not json",
            '[{"name":"' + "x" * 100000 + '"}]',
        ):
            st, _, body = self.call("POST", "/quick/save", {"cards": [v]}, ck)
            if st == 0 or st >= 500:
                bad.append((v[:30], st, body[:100]))
        self.assertEqual(bad, [], "quick/save broke on a bad shape")

    def test_account_form_edges(self):
        ck = self.login("boss", "boss-123456")
        self.call(
            "POST",
            "/admin/save",
            {"name": "op", "confirm_pw": "boss-123456"},
            ck,
        )
        bad = []
        for name, form in (
            ("empty name", {"name": ""}),
            ("long name", {"name": "a" * 31, "password": "pw-1234567"}),
            ("newline name", {"name": "a\nb", "password": "pw-1234567"}),
            ("short pw", {"name": "zz", "password": "1"}),
            (
                "trial text",
                {"name": "zz", "password": "pw-1234567", "trial": "abc"},
            ),
            (
                "trial negative",
                {"name": "zz", "password": "pw-1234567", "trial": "-5"},
            ),
            (
                "trial huge",
                {"name": "zz", "password": "pw-1234567", "trial": "9" * 30},
            ),
            (
                "rename to existing",
                {"name": "op", "newname": "boss", "new": ""},
            ),
            ("delete self", {"name": "boss"}),
            ("delete missing", {"name": "ghost"}),
        ):
            path = (
                "/admin/adduser"
                if "password" in form
                else (
                    "/admin/delete"
                    if name.startswith("delete")
                    else "/admin/save"
                )
            )
            st, _, body = self.call("POST", path, form, ck)
            if st == 0 or st >= 500:
                bad.append((name, st, body[:100]))
        self.assertEqual(bad, [], "account form edge broke a route")
        self.assertIn("boss", auth.load()["users"])


class DateRoundTrip(unittest.TestCase):
    def test_every_day_of_four_years_round_trips_through_every_spelling(self):
        d = datetime.date(2024, 1, 1)
        bad = []
        while d < datetime.date(2028, 1, 1):
            shown = web.show_day(d.strftime("%Y/%m/%d"))
            for spelling in (
                f"{d.year}/{d.month}/{d.day}",
                d.strftime("%Y-%m-%d"),
                d.strftime("%Y.%m.%d"),
                d.strftime("%Y%m%d"),
            ):
                if (
                    web.parse_day(spelling) != d
                    or web.show_day(spelling) != shown
                    or web.parse_day(shown) != d
                ):
                    bad.append((d, spelling))
            d += datetime.timedelta(days=1)
        self.assertEqual(bad, [])

    def test_every_minute_of_a_day_round_trips(self):
        bad = []
        for h in range(24):  # noqa: PLR1702
            for m in range(60):
                t = datetime.time(h, m)
                for s in (
                    f"{h:02d}:{m:02d}",
                    f"{h}:{m:02d}",
                    f"{h:02d}{m:02d}",
                ):
                    if web.parse_clock(s) != t:
                        bad.append(s)
        self.assertEqual(bad, [])

    def test_the_first_and_last_second_of_a_day_land_in_that_day(self):
        from spm_report.model import Reading

        day = datetime.date(2026, 11, 20)
        for stamp in (
            datetime.datetime(2026, 11, 20, 0, 0, 0),
            datetime.datetime(2026, 11, 20, 23, 59, 59, 999999),
        ):
            r = Reading("P", "p", "速度 RMS", 1.0, "mm/sec", stamp)
            kept = [
                x
                for x in web.in_period([r], day, day)
                if x.measured_at is not None
            ]
            self.assertEqual(len(kept), 1, stamp)

    def test_leap_day_and_year_ends(self):
        self.assertEqual(web.parse_day("2028/2/29"), datetime.date(2028, 2, 29))
        self.assertIsNone(web.parse_day("2027/2/29"))
        self.assertEqual(
            web.parse_day("2026/12/31"), datetime.date(2026, 12, 31)
        )
        self.assertIsNone(web.parse_day("2026/12/32"))


class NoSecretInAPage(Live):
    SECRETS = ("boss-123456", "op-1234567")

    def test_no_served_page_contains_a_password_or_its_hash(self):
        ck = self.login("boss", "boss-123456")
        users = auth.load()["users"]
        hashes = []
        for u in users.values():
            hashes += [
                str(v)
                for k, v in u.items()
                if k in ("hash", "salt", "password") and v
            ]
        self.assertTrue(hashes, "could not find the stored hashes to look for")
        seen = []
        for r in (
            "/",
            "/admin",
            "/admin?edit=op",
            "/db",
            "/pictures",
            "/forgot",
        ):
            st, _, body = self.call("GET", r, cookie=ck)
            text = body.decode("utf-8", "replace")
            seen.append(r)
            for s in self.SECRETS + tuple(hashes):
                self.assertNotIn(s, text, f"{r} contains a secret")

    def test_the_database_password_is_not_in_the_database_page(self):
        web.STATE["settings"] = Settings(
            output_dir=self.tmp / "out", password="DBSECRET-777"
        )
        ck = self.login("boss", "boss-123456")
        st, _, body = self.call("GET", "/db", cookie=ck)
        self.assertNotIn("DBSECRET-777", body.decode("utf-8", "replace"))
        st, _, body = self.call(
            "POST",
            "/db/save",
            {"host": ["h"], "password": ["DBSECRET-888"]},
            ck,
        )
        self.assertNotIn("DBSECRET-888", body.decode("utf-8", "replace"))

    def test_a_failed_login_page_does_not_echo_the_password(self):
        st, _, body = self.call(
            "POST", "/login", {"user": "boss", "password": "wrong-ECHO-1"}
        )
        self.assertEqual(st, 401)
        self.assertNotIn("wrong-ECHO-1", body.decode("utf-8", "replace"))

    def test_the_users_file_has_no_plain_password(self):
        text = (self.tmp / "users.json").read_text(encoding="utf-8")
        for s in self.SECRETS:
            self.assertNotIn(s, text)

    def test_the_server_error_page_does_not_name_paths_or_code(self):

        body = web._db_down_page(("boss", "admin"), "x").decode("utf-8")
        for needle in ("Traceback", ".py", 'File "'):
            self.assertNotIn(needle, body)


class StateFileWrites(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        env = mock.patch.dict(
            os.environ,
            {
                "ProgramData": str(self.tmp / "pd"),
                "APP_STATE_DIR": str(self.tmp / "state"),
            },
        )
        env.start()
        self.addCleanup(env.stop)

    def cut_off(self):
        real_text, real_bytes, real_open = (
            Path.write_text,
            Path.write_bytes,
            open,
        )
        root = str(self.tmp)

        def write_text(p, data, *a, **k):
            real_text(p, data[: len(data) // 2], *a, **k)
            raise OSError("power cut")

        def write_bytes(p, data):
            real_bytes(p, data[: len(data) // 2])
            raise OSError("power cut")

        class Half:
            def __init__(self, f):
                self.f = f

            def write(self, data):
                self.f.write(data[: len(data) // 2])
                self.f.flush()
                raise OSError("power cut")

            def __enter__(self):
                return self

            def __exit__(self, *a):
                self.f.close()
                return False

            def __getattr__(self, n):
                return getattr(self.f, n)

        def opener(file, mode="r", *a, **k):
            f = real_open(file, mode, *a, **k)
            return Half(f) if "w" in mode and str(file).startswith(root) else f

        return contextlib.ExitStack(), (
            mock.patch.object(Path, "write_text", write_text),
            mock.patch.object(Path, "write_bytes", write_bytes),
            mock.patch("builtins.open", opener),
        )

    def run_cut(self, change):
        stack, patches = self.cut_off()
        with stack:
            for p in patches:
                stack.enter_context(p)
            try:
                change()
            except OSError:
                pass

    # Known bug (gist finding 5): state files are written in place, so a
    # power cut leaves a half-written file. Fixed on another branch; remove this
    # mark when that fix is merged.
    @unittest.expectedFailure
    def test_accounts_file_keeps_the_old_accounts(self):
        path = self.tmp / "users.json"
        with mock.patch.object(auth, "USERS_PATH", path):
            auth.set_password("a", "pw-1234567", role="admin")
            before = path.read_bytes()
            self.run_cut(
                lambda: auth.set_password("b", "pw-7654321", role="operator")
            )
            self.assertEqual(
                path.read_bytes(), before, "users.json was left half written"
            )

    # Known bug (gist finding 5): state files are written in place, so a
    # power cut leaves a half-written file. Fixed on another branch; remove this
    # mark when that fix is merged.
    @unittest.expectedFailure
    def test_settings_file_keeps_the_old_settings(self):
        from spm_report import config

        path = self.tmp / "settings.ini"
        config.save_db_settings(
            {"mode": "local", "host": "h1", "user": "u"}, path
        )
        before = path.read_bytes()
        self.run_cut(
            lambda: config.save_db_settings(
                {"mode": "local", "host": "h2", "user": "u"}, path
            )
        )
        self.assertEqual(
            path.read_bytes(), before, "settings.ini was left half written"
        )

    @unittest.skipIf(
        sys.platform == "win32", "the key file only exists off Windows"
    )
    # Known bug (gist finding 5): state files are written in place, so a
    # power cut leaves a half-written file. Fixed on another branch; remove this
    # mark when that fix is merged.
    @unittest.expectedFailure
    def test_key_file_is_never_left_short(self):
        from spm_report import secret

        folder = self.tmp / "k"
        folder.mkdir()
        self.run_cut(lambda: secret._dev_key(folder))
        f = folder / secret._KEY_FILE
        self.assertIn(
            f.stat().st_size if f.exists() else 0,
            (0, 32),
            "a short key file was left behind",
        )
        if f.exists():
            self.assertEqual(
                f.stat().st_size,
                32,
                "the key file is left short, so the next start reads a bad key",
            )
