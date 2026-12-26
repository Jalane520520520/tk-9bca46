from spm_report import auth, web_admin, web_login, web_main_page, web_state
from spm_report.web_admin import AdminDialog
from tests import real_export
from tests.described_support import EVIL, MARK, Live
from tests.real_export import DATABASE, MACHINE
from tests.real_web import on_site

GET_ROUTES = [
    "/",
    "/download?f=x.docx",
    "/pictures",
    f"/picture?m={MACHINE}&db={DATABASE}",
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
            {"db": [DATABASE], "machine": [MACHINE], "item": ["速度 RMS"]},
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
                "db": [DATABASE],
                "machine": [MACHINE],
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
        yield "login error", web_login.login_page(error=EVIL)
        yield "login ok", web_login.login_page(ok=EVIL)
        yield "setup", web_login.setup_page(EVIL)
        yield "forgot", web_login.forgot_page(EVIL)
        yield "pictures msg", web_admin.pictures_page(boss, msg=EVIL)
        yield "pictures error", web_admin.pictures_page(boss, error=EVIL)
        yield "admin msg", web_admin.admin_page(boss, msg=EVIL)
        yield "admin error", web_admin.admin_page(boss, error=EVIL)
        yield "db msg", web_admin.db_page(boss, msg=EVIL)
        yield "db error", web_admin.db_page(boss, error=EVIL)
        yield "db down", web_login.db_down_page(boss, EVIL)
        yield "main msg", web_main_page.main_page(boss, msg=EVIL)
        yield "main link", web_main_page.main_page(boss, msg="ok", link=EVIL)

    def test_messages_are_escaped_in_every_page(self):
        bad = [n for n, body in self.pages() if f"<{MARK}".encode() in body]
        self.assertEqual(bad, [], "unescaped markup in the page")

    def test_names_from_the_database_are_escaped(self):
        src = real_export.real_source(
            self.tmp / "marked",
            edit=lambda name, text: (
                text.replace(f'"{MACHINE}"', f'"<{MARK}>M"').replace(
                    '"分配箱"', f'"<{MARK}>name"'
                )
                if name == "设备表.csv"
                else text
            ),
        )
        web_state.STATE["source"] = on_site(
            src, {f"<{MARK}>M": f"<{MARK}>site"}
        )
        body = web_main_page.main_page(("boss", "admin"))
        self.assertNotIn(f"<{MARK}".encode(), body)
        self.assertIn(f"&lt;{MARK}&gt;name".encode(), body)
        st, _, body = self.call(
            "POST",
            "/devices",
            {"db": [DATABASE]},
            self.login("boss", "boss-123456"),
        )
        self.assertNotIn(f"<{MARK}".encode(), body)

    def test_account_names_are_escaped_in_the_admin_page(self):
        auth.set_password(f"<{MARK}>n", "pw-1234567", role="operator")
        body = web_admin.admin_page(("boss", "admin"))
        self.assertNotIn(f"<{MARK}".encode(), body)
        body = web_admin.admin_page(
            ("boss", "admin"), dialog=AdminDialog(edit=f"<{MARK}>n")
        )
        self.assertNotIn(f"<{MARK}".encode(), body)

    def test_the_user_name_is_escaped_in_the_main_page(self):
        body = web_main_page.main_page((f"<{MARK}>u", "operator"))
        self.assertNotIn(f"<{MARK}".encode(), body)

    def test_a_title_typed_into_the_form_is_escaped_in_the_preview(self):
        ck = self.login("boss", "boss-123456")
        st, _, body = self.call(
            "POST",
            "/preview",
            {
                "db": [DATABASE],
                "machine": [MACHINE],
                "item": ["速度 RMS"],
                "title": [EVIL],
            },
            ck,
        )
        self.assertEqual(st, 200)
        self.assertNotIn(f"<{MARK}".encode(), body)
        self.assertNotIn(f"<{MARK}2".encode(), body)


class FormEdges(Live):
    GOOD = {"db": [DATABASE], "machine": [MACHINE], "item": ["速度 RMS"]}

    def edge_forms(self):
        g = self.GOOD
        yield "empty", {}
        yield "no machine", {"db": [DATABASE], "item": ["速度 RMS"]}
        yield "no item", {"db": [DATABASE], "machine": [MACHINE]}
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
        yield (
            "threshold text",
            {**g, "th_all": ["abc"], f"th|{MACHINE}|x": ["inf"]},
        )
        yield "threshold nan", {**g, "th_all": ["nan"], "th_for": ["-1e999"]}
        yield "period junk", {**g, "period": ["??"]}
        yield "every junk", {**g, "every": ["0"]}
        yield "many machines", {**g, "machine": [MACHINE] * 5000}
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

    def test_malformed_request_bodies(self):
        ck = self.login("boss", "boss-123456")
        bad = []
        for name, kw in (
            ("not utf8", dict(raw=b"db=\xff\xfe&machine=" + MACHINE.encode())),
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
