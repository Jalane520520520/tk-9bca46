import os
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

from spm_report import (
    gui,
    render_report,
    web_post_report,
    web_report,
    web_state,
)
from spm_report import selfcheck as sc
from spm_report.made_files import NotMadeByTheApp, is_made, start_made
from tests.web_support import F, Web, make_report


class OpeningOnlyWhatTheAppMade(Web):
    USER = ("admin", "admin")

    def setUp(self):
        super().setUp()
        (self.tmp / "out").mkdir()
        self.opened = []
        for p in (
            mock.patch.object(
                render_report,
                "build_report",
                lambda devices, cfg, out, options, now: Path(out).write_bytes(
                    b"x"
                ),
            ),
            mock.patch.object(
                os,
                "startfile",
                lambda path, verb: self.opened.append((str(path), verb)),
                create=True,
            ),
            mock.patch.object(sys, "platform", "win32"),
        ):
            p.start()
            self.addCleanup(p.stop)

    def a_report(self) -> Path:
        got, problem = make_report(self.USER, F())
        self.assertEqual(problem, "")
        return got.path

    def a_file_the_app_did_not_make(self, name="x.docx") -> Path:
        path = self.tmp / "elsewhere" / name
        path.parent.mkdir(exist_ok=True)
        path.write_bytes(b"x")
        return path

    def test_a_report_the_app_just_wrote_opens(self):
        report = self.a_report()
        start_made(report)
        self.assertEqual(self.opened, [(str(report), "open")])

    def test_a_report_the_app_just_wrote_prints(self):
        report = self.a_report()
        self.assertEqual(web_post_report.print_file(str(report)), (True, ""))
        self.assertEqual(self.opened, [(str(report), "print")])

    def test_a_file_outside_the_apps_output_is_refused(self):
        self.a_report()
        stranger = self.a_file_the_app_did_not_make()
        with self.assertRaises(NotMadeByTheApp):
            start_made(stranger)
        with self.assertRaises(NotMadeByTheApp):
            start_made(stranger, "print")
        self.assertEqual(self.opened, [])

    def test_printing_a_file_the_app_did_not_make_is_refused_not_blamed_on_word(
        self,
    ):
        stranger = self.a_file_the_app_did_not_make()
        with self.assertRaises(NotMadeByTheApp):
            web_post_report.print_file(str(stranger))
        self.assertEqual(self.opened, [])

    def test_opening_a_file_the_app_did_not_make_is_refused_out_loud(self):
        stranger = self.a_file_the_app_did_not_make()
        with (
            mock.patch.object(
                web_report.threading,
                "Thread",
                lambda target, args, daemon: types.SimpleNamespace(
                    start=lambda: target(*args)
                ),
            ),
            self.assertRaises(NotMadeByTheApp),
        ):
            web_report.open_file(str(stranger))
        self.assertEqual(self.opened, [])

    def test_a_file_with_a_reports_name_in_another_folder_is_refused(self):
        report = self.a_report()
        twin = self.a_file_the_app_did_not_make(report.name)
        with self.assertRaises(NotMadeByTheApp):
            start_made(twin)

    def test_a_path_that_climbs_out_of_a_report_folder_is_refused(self):
        report = self.a_report()
        stranger = self.a_file_the_app_did_not_make()
        climbing = report.parent / ".." / "elsewhere" / stranger.name
        self.assertTrue(climbing.is_file())
        with self.assertRaises(NotMadeByTheApp):
            start_made(climbing)

    def test_another_spelling_of_a_report_path_still_opens(self):
        report = self.a_report()
        start_made(report.parent / ".." / "out" / report.name)
        self.assertEqual(len(self.opened), 1)

    def test_a_report_from_before_a_restart_is_refused(self):
        report = self.a_report()
        web_state.STATE.pop("made")
        with self.assertRaises(NotMadeByTheApp):
            start_made(report)

    def test_the_output_folder_does_not_vouch_for_files_put_in_it(self):
        self.a_report()
        planted = self.tmp / "out" / "planted.exe"
        planted.write_bytes(b"x")
        gui.App.open_folder(
            types.SimpleNamespace(settings=web_state.STATE["settings"])
        )
        with self.assertRaises(NotMadeByTheApp):
            start_made(planted)

    def test_the_gui_opens_the_output_folder(self):
        settings = web_state.STATE["settings"]
        gui.App.open_folder(types.SimpleNamespace(settings=settings))
        self.assertEqual(self.opened, [(str(settings.output_dir), "open")])

    def test_the_self_check_opens_the_result_it_wrote(self):
        with (
            tempfile.TemporaryDirectory() as d,
            mock.patch.object(
                sc,
                "all_checks",
                return_value=[("电脑名", lambda: (sc.OK, "PC"))],
            ),
            mock.patch.object(sc, "desktop_dir", return_value=Path(d)),
        ):
            path = sc.main()
        self.assertEqual(self.opened, [(str(path), "open")])

    def test_a_refused_file_is_not_a_download_link_either(self):
        stranger = self.a_file_the_app_did_not_make()
        self.assertFalse(is_made(stranger))
        self.assertIsNone(web_report.made_file(stranger.name, self.USER))


if __name__ == "__main__":
    unittest.main()
