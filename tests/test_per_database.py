import json
import struct
import tempfile
import unittest
import zlib
from pathlib import Path
from unittest.mock import patch

from docx import Document

from spm_report import ui_settings, web_form, web_state
from spm_report.config import ReportConfig
from spm_report.model import Machine
from spm_report.render_word import find_picture, save_picture
from tests.real_export import DATABASE, MACHINE, RENAMED, SECOND, Databases

TODAY = {"速度 RMS": {"预警": 4.0}}


def _png(w=16, h=10):
    raw = b"".join(b"\x00" + b"\xff\x00\x00" * w for _ in range(h))

    def chunk(kind, body):
        return (
            struct.pack(">I", len(body))
            + kind
            + body
            + struct.pack(">I", zlib.crc32(kind + body))
        )

    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
        + chunk(b"IDAT", zlib.compress(raw))
        + chunk(b"IEND", b"")
    )


PIXEL = _png()


class LimitsPerDatabaseTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / "ui_settings.json"
        patcher = patch.object(ui_settings, "PATH", self.path)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.addCleanup(self.tmp.cleanup)
        self.old = {
            "title": "T",
            "thresholds": {},
            "device_thresholds": {"M1": TODAY, "M9": {"HDm": {"停机": 9.0}}},
        }
        self.path.write_text(
            json.dumps(self.old, ensure_ascii=False), encoding="utf-8"
        )

    def limits(self, db, no="M1"):
        return (
            web_form.form_thresholds({"db": [db]})
            .per.get(no, {})
            .get("速度 RMS")
        )

    def edit(self, db, no, value):
        got = {"": {}, no: {"速度 RMS": {"预警": value}}}
        web_form.save_admin_settings(
            {"title": ["T"], "db": [db], "th_all": [json.dumps(got)]}
        )

    def test_first_start_with_an_old_file_every_database_starts_with_todays_limits(
        self,
    ):
        self.assertEqual(self.limits("A"), {"预警": 4.0})
        self.assertEqual(self.limits("B"), {"预警": 4.0})

    def test_a_change_in_one_database_leaves_the_others_alone_and_later_starts_keep_it(
        self,
    ):
        self.edit("A", "M1", 5.5)
        self.assertEqual(self.limits("A"), {"预警": 5.5})
        self.assertEqual(self.limits("B"), {"预警": 4.0})
        self.assertEqual(
            self.limits("A"), {"预警": 5.5}
        )  # second start: nothing is copied over the edit

    def test_the_old_keys_stay_as_they_were_so_the_old_version_still_reads_them(
        self,
    ):
        self.edit("A", "M1", 5.5)
        saved = json.loads(self.path.read_text(encoding="utf-8"))
        old = saved["device_thresholds"]
        self.assertEqual(
            (old["M1"]["速度 RMS"], old["M9"]["HDm"]),
            ({"预警": 4.0}, {"停机": 9.0}),
        )
        self.assertEqual(saved["title"], "T")

    def test_a_machine_that_exists_in_one_database_only(self):
        self.edit("A", "ONLY-A", 1.0)
        self.assertEqual(self.limits("A", "ONLY-A"), {"预警": 1.0})
        self.assertIsNone(self.limits("B", "ONLY-A"))

    def test_database_names_with_unsafe_characters_are_only_keys_in_the_file(
        self,
    ):
        for db in ("a/b", "..", "x:y|z", "库 名\\1", ""):
            self.edit(db, "M1", 2.0)
            self.assertEqual(self.limits(db), {"预警": 2.0}, db)
        self.assertEqual(self.limits("other"), {"预警": 4.0})

    def test_the_page_and_a_saved_report_use_the_limits_of_the_chosen_database(
        self,
    ):
        self.edit(SECOND, "M1", 5.5)
        form = {
            "db": [SECOND],
            "machine": [MACHINE, RENAMED],
            "item": ["速度 RMS"],
            "period": ["latest"],
        }
        with tempfile.TemporaryDirectory() as folder:
            with patch.dict(web_state.STATE, {"source": Databases(folder)}):
                devices = web_form.selection(form)[0].devices
        self.assertEqual(
            {m.db for m, _ in devices}, {SECOND}
        )  # every machine knows its database
        self.assertEqual(
            web_form.form_thresholds({"db": [SECOND]}).per["M1"]["速度 RMS"],
            {"预警": 5.5},
        )  # no th_all, like a saved report
        self.assertEqual(
            web_form.form_thresholds({"db": [DATABASE]}).per["M1"]["速度 RMS"],
            {"预警": 4.0},
        )


class PicturesPerDatabaseTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.folder = Path(self.tmp.name) / "pictures"
        self.folder.mkdir()
        (self.folder / "M1.png").write_bytes(b"today")

    def test_every_database_starts_with_todays_picture(self):
        self.assertEqual(
            find_picture(self.folder, "M1", "A"), self.folder / "M1.png"
        )
        self.assertEqual(
            find_picture(self.folder, "M1", "B"), self.folder / "M1.png"
        )
        self.assertEqual(
            find_picture(self.folder, "M1", ""), self.folder / "M1.png"
        )

    def test_a_new_picture_in_one_database_leaves_the_others_and_todays_file_alone(
        self,
    ):
        save_picture(self.folder, "A", "M1", ".jpg", b"new")
        self.assertEqual(
            find_picture(self.folder, "M1", "A").read_bytes(), b"new"
        )
        self.assertEqual(
            find_picture(self.folder, "M1", "B").read_bytes(), b"today"
        )
        self.assertEqual(
            (self.folder / "M1.png").read_bytes(), b"today"
        )  # the old version still sees what it saw
        save_picture(
            self.folder, "A", "M1", ".png", b"newer"
        )  # replaces, does not leave two pictures of A
        self.assertEqual(
            find_picture(self.folder, "M1", "A").read_bytes(), b"newer"
        )

    def test_a_machine_that_exists_in_one_database_only(self):
        save_picture(self.folder, "A", "ONLY-A", ".png", b"x")
        self.assertIsNotNone(find_picture(self.folder, "ONLY-A", "A"))
        self.assertIsNone(find_picture(self.folder, "ONLY-A", "B"))

    def test_unsafe_database_names_and_machine_numbers_stay_inside_the_picture_folder(
        self,
    ):
        for db in (
            "a/b",
            "..",
            ".",
            "x:y",
            "CON",
            "库\\名",
            "end.",
            "库" * 120,
            "a" * 300,
        ):
            for no in ("M1", "a/b", "..", "x:y"):
                save_picture(self.folder, db, no, ".png", b"p")
                got = find_picture(self.folder, no, db)
                self.assertEqual(got.read_bytes(), b"p", (db, no))
                self.assertTrue(
                    got.resolve().is_relative_to(self.folder.resolve()),
                    (db, no),
                )
                self.assertLess(len(got.name), 200)
        self.assertEqual(
            sorted(p.name for p in self.folder.iterdir() if p.is_file()),
            ["M1.png"],
        )

    def test_word_report_uses_the_picture_of_the_machines_database(self):
        from spm_report.model import Reading
        from spm_report.render_report import build_report

        (self.folder / "M1.png").write_bytes(PIXEL)
        save_picture(self.folder, "A", "M1", ".png", PIXEL)
        cfg = ReportConfig(picture_dir=self.folder, limits=[])
        for db, shapes in (("A", 1), ("B", 1)):
            out = Path(self.tmp.name) / f"{db}.docx"
            build_report(
                [
                    (
                        Machine("M1", "M1", "x", db=db),
                        [Reading("01", "p", "HDm", 1.0, "HDn", None)],
                    )
                ],
                cfg,
                out,
            )
            self.assertEqual(len(Document(str(out)).inline_shapes), shapes)
        (
            self.folder / "M1.png"
        ).unlink()  # today's picture gone: B has none, A keeps its own
        counts = {}
        for db in ("A", "B"):
            out = Path(self.tmp.name) / f"{db}2.docx"
            build_report(
                [
                    (
                        Machine("M1", "M1", "x", db=db),
                        [Reading("01", "p", "HDm", 1.0, "HDn", None)],
                    )
                ],
                cfg,
                out,
            )
            counts[db] = len(Document(str(out)).inline_shapes)
        self.assertEqual(counts, {"A": 1, "B": 0})


if __name__ == "__main__":
    unittest.main()
