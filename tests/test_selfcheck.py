import socket
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from spm_report import selfcheck as sc


class RunChecks(unittest.TestCase):
    def test_exception_becomes_unknown_not_pass(self):
        def boom():
            raise OSError("拒绝访问")

        items = sc.run_checks(
            [("杀毒软件", boom), ("电脑名", lambda: (sc.OK, "PC-1"))]
        )
        self.assertEqual(items[0].state, sc.UNKNOWN)
        self.assertIn("拒绝访问", items[0].value)
        self.assertEqual(items[1].state, sc.OK)

    def test_render_lists_every_item_and_counts(self):
        items = [
            sc.Item("A", sc.OK, "1"),
            sc.Item("B", sc.BAD, "2"),
            sc.Item("C", sc.UNKNOWN, "3"),
        ]
        text = sc.render(items, "PC-1", "2026-11-22 10:00:00")
        for line in ("[通过] A：1", "[有问题] B：2", "[没查到] C：3", "PC-1"):
            self.assertIn(line, text)
        self.assertIn("有问题 1 项，没查到 1 项", text)


class Checks(unittest.TestCase):
    def test_office_uses_windows_association(self):
        wps = (
            "WPS Office",
            r"C:\\Users\\admin\\AppData\\Local\\Kingsoft\\WPS Office\\office6\\wps.exe",
        )
        with mock.patch.object(sc, "_opener", return_value=wps):
            state, value = sc.check_office()
        self.assertEqual(state, sc.OK)
        self.assertIn("WPS Office", value)
        with mock.patch.object(sc, "_opener", return_value=("", "")):
            state, value = sc.check_office()
        self.assertEqual(state, sc.BAD)
        self.assertIn("内置 PDF", value)

    def test_dotnet_threshold(self):
        with mock.patch.object(
            sc.desktop, "dotnet_release", return_value=394801
        ):
            self.assertEqual(sc.check_dotnet()[0], sc.BAD)
        with mock.patch.object(
            sc.desktop, "dotnet_release", return_value=533509
        ):
            self.assertEqual(sc.check_dotnet(), (sc.OK, "Release 533509"))

    def test_webview2_missing_is_bad(self):
        with mock.patch.object(sc.desktop, "runtime_version", return_value=""):
            self.assertEqual(sc.check_webview2()[0], sc.BAD)
        with mock.patch.object(
            sc.desktop, "runtime_version", return_value="157.0.4341.46"
        ):
            self.assertEqual(sc.check_webview2(), (sc.OK, "157.0.4341.46"))

    def test_printer(self):
        with mock.patch.object(sc, "_ps_json", return_value=[]):
            self.assertIn("没有打印机", sc.check_printer()[1])
        with mock.patch.object(
            sc,
            "_ps_json",
            return_value={"Name": "Microsoft Print to PDF", "Default": False},
        ):
            state, value = sc.check_printer()
        self.assertEqual(state, sc.BAD)
        self.assertIn("没设默认（Microsoft Print to PDF）", value)
        rows = [
            {"Name": "Microsoft Print to PDF", "Default": False},
            {"Name": "HP LaserJet", "Default": True},
        ]
        with mock.patch.object(sc, "_ps_json", return_value=rows):
            self.assertEqual(
                sc.check_printer(), (sc.OK, "HP LaserJet（共 2 台）")
            )

    def test_antivirus_empty_is_unknown(self):
        with mock.patch.object(sc, "_ps_json", return_value=[]):
            self.assertEqual(sc.check_antivirus()[0], sc.UNKNOWN)
        with mock.patch.object(
            sc,
            "_ps_json",
            return_value=[
                {"displayName": "360安全卫士"},
                {"displayName": "Windows Defender"},
            ],
        ):
            self.assertEqual(
                sc.check_antivirus(), (sc.OK, "360安全卫士、Windows Defender")
            )


class Server(unittest.TestCase):
    def test_parse(self):
        self.assertEqual(
            sc.parse_server("192.168.1.5,1444"), ("192.168.1.5", "", 1444)
        )
        self.assertEqual(
            sc.parse_server("HOST\\SQLEXPRESS"), ("HOST", "SQLEXPRESS", None)
        )
        self.assertEqual(
            sc.parse_server(".\\SQLEXPRESS"), ("127.0.0.1", "SQLEXPRESS", None)
        )
        self.assertEqual(sc.parse_server("(local)"), ("127.0.0.1", "", 1433))

    def test_browser_reply(self):
        raw = b"\x05\x50\x00ServerName;HOST;InstanceName;SQLEXPRESS;IsClustered;No;Version;16.0;tcp;50123;;"
        self.assertEqual(sc.parse_browser(raw, "sqlexpress"), 50123)
        self.assertIsNone(sc.parse_browser(raw, "OTHER"))

    def test_no_settings_is_unknown(self):
        with tempfile.TemporaryDirectory() as d:
            state, value = sc.check_target([Path(d) / "settings.ini"])
        self.assertEqual(state, sc.UNKNOWN)
        self.assertIn("settings.ini", value)

    def test_unreachable_server_is_bad_in_chinese(self):
        with tempfile.TemporaryDirectory() as d:
            ini = Path(d) / "settings.ini"
            ini.write_text(
                "[数据源]\n类型 = sql\n模式 = 远端\n主机 = 10.255.255.1\n端口 = 1433\n",
                encoding="utf-8",
            )
            with mock.patch.object(
                sc.socket,
                "create_connection",
                side_effect=socket.timeout("timed out"),
            ):
                state, value = sc.check_target([ini])
        self.assertEqual(state, sc.BAD)
        self.assertIn("10.255.255.1", value)
        self.assertIn("连不上", value)

    def test_instance_without_browser_reply_is_bad(self):
        with tempfile.TemporaryDirectory() as d:
            ini = Path(d) / "settings.ini"
            ini.write_text(
                "[数据源]\n类型 = sql\n模式 = 远端\n主机 = HOST\\SQLEXPRESS\n",
                encoding="utf-8",
            )
            with mock.patch.object(sc, "browser_port", return_value=None):
                state, value = sc.check_target([ini])
        self.assertEqual(state, sc.BAD)
        self.assertIn("1434", value)


class Main(unittest.TestCase):
    def test_writes_report_file(self):
        with tempfile.TemporaryDirectory() as d:
            with (
                mock.patch.object(
                    sc,
                    "all_checks",
                    return_value=[("电脑名", lambda: (sc.OK, "PC-1"))],
                ),
                mock.patch.object(
                    sc.socket, "gethostname", return_value="PC-1"
                ),
            ):
                path = sc.main(out_dir=Path(d), open_file=False)
            self.assertTrue(path.name.startswith("SPM自检_PC-1_"))
            self.assertIn(
                "[通过] 电脑名：PC-1", path.read_text(encoding="utf-8-sig")
            )


if __name__ == "__main__":
    unittest.main()
