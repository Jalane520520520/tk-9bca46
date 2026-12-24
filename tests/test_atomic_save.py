import configparser
import datetime
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from spm_report import auth, config, license, secret, ui_settings

REAL_REPLACE = os.replace


class Boom(OSError):
    pass


def tmp_files(folder):
    return sorted(
        p.name for p in Path(folder).iterdir() if p.name.endswith(".tmp")
    )


class SettingsIni(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.path = self.dir / "settings.ini"
        self.values = {
            "模式": "远端",
            "主机": "10.0.0.5",
            "端口": "1433",
            "登录方式": "sql",
            "账号": "u",
            "密码": "first-pass",
            "数据库": "F",
        }
        config.save_db_settings(self.values, self.path)
        self.old = self.path.read_bytes()

    def test_a_write_that_fails_keeps_the_old_file(self):
        with (
            mock.patch.object(
                configparser.ConfigParser,
                "write",
                side_effect=Boom("disk full"),
            ),
            self.assertRaises(Boom),
        ):
            config.save_db_settings(
                dict(self.values, 主机="10.9.9.9"), self.path
            )
        self.assertEqual(self.path.read_bytes(), self.old)
        s = config.load_settings(self.path)
        self.assertEqual(
            (s.source, s.server, s.user, s.password),
            ("sql", "10.0.0.5,1433", "u", "first-pass"),
        )

    def test_a_write_cut_off_half_way_keeps_the_old_file(self):
        real_open = open

        def cut(file, mode="r", *a, **k):
            f = real_open(file, mode, *a, **k)
            if "w" in mode:
                real_write = f.write
                f.write = lambda text: (
                    real_write(text[:5]),
                    (_ for _ in ()).throw(Boom("power")),
                )[1]
            return f

        with mock.patch("builtins.open", cut), self.assertRaises(Boom):
            config.save_db_settings(
                dict(self.values, 主机="10.9.9.9"), self.path
            )
        self.assertEqual(self.path.read_bytes(), self.old)
        self.assertEqual(tmp_files(self.dir), [])

    def test_a_replace_that_fails_keeps_the_old_file_and_leaves_no_temp_file(
        self,
    ):
        with (
            mock.patch("os.replace", side_effect=Boom("locked")),
            mock.patch("time.sleep"),
            self.assertRaises(OSError),
        ):
            config.save_db_settings(
                dict(self.values, 主机="10.9.9.9"), self.path
            )
        self.assertEqual(self.path.read_bytes(), self.old)
        self.assertEqual(tmp_files(self.dir), [])

    def test_a_replace_blocked_for_a_moment_is_tried_again(self):
        calls = []

        def flaky(src, dst):
            calls.append(1)
            if len(calls) < 3:
                raise PermissionError("in use by another process")
            return REAL_REPLACE(src, dst)

        with mock.patch("os.replace", flaky), mock.patch("time.sleep"):
            config.save_db_settings(
                dict(self.values, 主机="10.9.9.9"), self.path
            )
        self.assertEqual(len(calls), 3)
        self.assertEqual(
            config.load_settings(self.path).server, "10.9.9.9,1433"
        )
        self.assertEqual(tmp_files(self.dir), [])

    def test_a_good_save_replaces_the_file_and_an_old_format_file_still_loads(
        self,
    ):
        self.path.write_text(
            "[数据源]\n类型 = sql\n服务器 = h,1433\n登录方式 = sql\n账号 = a\n密码 = plain\n",
            encoding="utf-8",
        )
        s = config.load_settings(self.path)
        self.assertEqual(
            (s.server, s.user, s.password), ("h,1433", "a", "plain")
        )
        config.save_db_settings(self.values, self.path)
        self.assertEqual(config.load_settings(self.path).password, "first-pass")


class UsersJson(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.path = self.dir / "users.json"
        self.mirror = self.dir / "mirror" / "users.json"
        p = mock.patch.object(
            auth, "_mirrors", side_effect=lambda path: [self.mirror]
        )
        p.start()
        self.addCleanup(p.stop)
        auth.save(
            {
                "users": {
                    "admin": {
                        "role": "admin",
                        "salt": "00",
                        "hash": "x",
                        "iterations": 1,
                    }
                }
            },
            self.path,
        )
        self.old, self.old_mirror = (
            self.path.read_bytes(),
            self.mirror.read_bytes(),
        )

    def test_a_save_that_fails_keeps_the_old_accounts_in_both_places(self):
        with (
            mock.patch("os.replace", side_effect=Boom("locked")),
            mock.patch("time.sleep"),
            self.assertRaises(OSError),
        ):
            auth.save({"users": {}}, self.path)
        self.assertEqual(
            (self.path.read_bytes(), self.mirror.read_bytes()),
            (self.old, self.old_mirror),
        )
        self.assertIn("admin", auth.load(self.path)["users"])
        self.assertEqual(tmp_files(self.dir), [])

    def test_a_good_save_is_read_back(self):
        auth.save(
            {"users": {"admin": {"role": "admin"}, "op": {"role": "operator"}}},
            self.path,
        )
        self.assertEqual(sorted(auth.load(self.path)["users"]), ["admin", "op"])


class UiSettings(unittest.TestCase):
    def test_a_replace_blocked_for_a_moment_is_tried_again(self):
        path = Path(tempfile.mkdtemp()) / "ui_settings.json"
        ui_settings.save({"title": "旧", "thresholds": {}}, path)
        calls = []

        def flaky(src, dst):
            calls.append(1)
            if len(calls) < 2:
                raise PermissionError("in use by another process")
            return REAL_REPLACE(src, dst)

        with mock.patch("os.replace", flaky), mock.patch("time.sleep"):
            ui_settings.save({"title": "新", "thresholds": {}}, path)
        self.assertEqual(json.loads(path.read_text("utf-8"))["title"], "新")

    def test_a_failed_save_keeps_the_old_file(self):
        path = Path(tempfile.mkdtemp()) / "ui_settings.json"
        ui_settings.save({"title": "旧", "thresholds": {}}, path)
        old = path.read_bytes()
        with (
            mock.patch("os.replace", side_effect=Boom("locked")),
            mock.patch("time.sleep"),
            self.assertRaises(OSError),
        ):
            ui_settings.save({"title": "新", "thresholds": {}}, path)
        self.assertEqual(path.read_bytes(), old)
        self.assertEqual(tmp_files(path.parent), [])


class SmallStateFiles(unittest.TestCase):
    def test_the_licence_clock_keeps_its_old_file_when_a_save_fails(self):
        folder = Path(tempfile.mkdtemp())
        with mock.patch.dict(os.environ, {"ProgramData": ""}):
            license.write_last_seen(folder, "M1", datetime.date(2026, 12, 1))
            path = folder / license.STATE_NAME
            old = path.read_bytes()
            with (
                mock.patch("os.replace", side_effect=Boom("locked")),
                mock.patch("time.sleep"),
            ):
                license.write_last_seen(
                    folder, "M1", datetime.date(2026, 12, 2)
                )
        self.assertEqual(path.read_bytes(), old)
        self.assertEqual(json.loads(old)["last_seen"], "2026-12-01")

    def test_the_machine_code_file_keeps_its_old_text_when_a_save_fails(self):
        folder = Path(tempfile.mkdtemp())
        license._write_code_file(folder, "OLD-CODE")
        path = folder / license.CODE_NAME
        with (
            mock.patch("os.replace", side_effect=Boom("locked")),
            mock.patch("time.sleep"),
        ):
            license._write_code_file(folder, "NEW-CODE")
        self.assertEqual(path.read_text("utf-8").strip(), "OLD-CODE")

    def test_the_dev_key_is_never_left_half_written(self):
        folder = Path(tempfile.mkdtemp())
        with (
            mock.patch("os.replace", side_effect=Boom("locked")),
            mock.patch("time.sleep"),
            self.assertRaises(OSError),
        ):
            secret._dev_key(folder)
        self.assertEqual([p for p in folder.iterdir()], [])
        self.assertEqual(len(secret._dev_key(folder)), 32)


if __name__ == "__main__":
    unittest.main()
