"""Ticket 19, spec story 49: a download or open link gives only the Report it was made for, to the account that made it.

Data: the Client's real Database export (tests/real_export.py); the Reports are made by the app's own renderer.
"""

import json
import unittest
import urllib.parse
from pathlib import Path
from unittest import mock

from spm_report import web_report
from tests import real_export
from tests.live_app import LiveApp
from tests.real_export import DATABASE, MACHINE

POINT = (
    f"{MACHINE}-10"  # real Readings on both days: 0.0236 (08-11), 0.029 (08-12)
)


class ReportLinks(LiveApp):
    accounts = (("admin", "admin"), ("op", "operator"), ("op2", "operator"))

    def make(self, who, fname="日报", outdir=None):
        """The account makes a Word Report; returns the link on the page it gets back."""
        folder = Path(outdir or self.d / "out")
        folder.mkdir(exist_ok=True)
        out = self.req(
            "POST",
            "/generate",
            {
                "db": DATABASE,
                "machine": MACHINE,
                "item": "速度 RMS",
                "period": "latest",
                "fname": fname,
                "outdir": str(folder),
            },
            who,
        )
        self.assertIn("已生成 1 台设备", out.text)
        return self.download_link(out.text)

    def test_each_link_gives_the_file_it_was_made_for(self):
        """The same file name in two folders: each link gives its own folder's Report."""
        links = {}
        for folder in ("a", "b"):
            if folder == "b":  # the second Report reads a different value
                real_export.one_value_changed(
                    self.src, MACHINE, POINT, "速度 RMS", 4.8
                )
            links[folder] = self.make("op", outdir=self.d / folder)
        mine = {
            folder: (self.d / folder / "日报.docx").read_bytes()
            for folder in links
        }
        self.assertNotEqual(mine["a"], mine["b"])
        for folder, link in links.items():
            got = self.req("GET", link, who="op")
            self.assertEqual(
                (got.status, got.body), (200, mine[folder]), folder
            )

    def test_a_link_gives_nothing_to_another_account(self):
        link = self.make("op")
        for other in ("op2", "admin"):
            with self.subTest(other):
                self.assertEqual(self.req("GET", link, who=other).status, 404)
        self.assertEqual(self.req("GET", link, who="op").status, 200)

    def test_a_link_to_a_report_in_a_chosen_folder_gives_nothing_to_another_account(
        self,
    ):
        (self.d / "mine").mkdir()
        link = self.make("op", outdir=self.d / "mine")
        self.assertEqual(self.req("GET", link, who="op2").status, 404)
        self.assertEqual(self.req("GET", link, who="op").status, 200)

    def test_two_accounts_with_one_file_name_each_get_their_own_report(self):
        links = {who: self.make(who) for who in ("op", "op2")}
        self.assertNotEqual(links["op"], links["op2"])
        for who, other in (("op", "op2"), ("op2", "op")):
            with self.subTest(who):
                self.assertEqual(
                    self.req("GET", links[who], who=who).status, 200
                )
                self.assertEqual(
                    self.req("GET", links[who], who=other).status, 404
                )

    def test_open_works_only_for_the_account_that_made_the_report(self):
        name = urllib.parse.parse_qs(
            urllib.parse.urlparse(self.make("op")).query
        )["f"][0]
        for who, ok in (("op", True), ("op2", False)):
            with self.subTest(who):
                got = json.loads(
                    self.req("POST", "/open", {"f": name}, who).text
                )
                self.assertIs(got["ok"], ok)

    def test_a_file_in_the_report_folder_nobody_made_gives_nothing(self):
        """No fallback to the folder: a name the app has no record of is not a link (story 49)."""
        (self.d / "out" / "stray.docx").write_bytes(b"x")
        for who in ("op", "admin"):
            with self.subTest(who):
                got = self.req("GET", "/download?f=stray.docx", who=who)
                self.assertEqual(got.status, 404)

    def test_a_link_is_dead_after_a_restart_for_everyone_and_the_file_stays(
        self,
    ):
        link = self.make("op")
        report = (self.d / "out" / "日报.docx").read_bytes()
        self.httpd.shutdown()
        self.start(restart=True)
        for who in ("op", "op2", "admin"):
            with self.subTest(who):
                self.assertEqual(self.req("GET", link, who=who).status, 404)
        self.assertEqual((self.d / "out" / "日报.docx").read_bytes(), report)

    def test_the_demo_report_is_for_the_account_that_asked(self):
        got = self.req("GET", "/demo", who="op")
        self.assertEqual(got.status, 302)
        link = got.location
        self.assertEqual(self.req("GET", link, who="op").status, 200)
        self.assertEqual(self.req("GET", link, who="op2").status, 404)
        self.assertEqual(self.req("GET", link, who="admin").status, 404)

    def test_only_the_newest_links_are_kept(self):
        with mock.patch.object(web_report, "MAX_LINKS", 2):
            links = [
                self.make("op", outdir=self.d / f"folder{i}") for i in range(3)
            ]
        self.assertEqual(
            [self.req("GET", link, who="op").status for link in links],
            [404, 200, 200],
        )


if __name__ == "__main__":
    unittest.main()
