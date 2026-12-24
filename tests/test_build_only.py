import base64
import contextlib
import importlib.util
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]


def load_builder():
    spec = importlib.util.spec_from_file_location(
        "spm_build_test", ROOT / "tools/build_on_wuying.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class BuildOnlyTest(unittest.TestCase):
    def test_build_only_never_installs_publishes_or_deletes(self):
        builder = load_builder()
        report = {
            "run_id": "abc123",
            "release": True,
            "build_only": True,
            "installer": True,
            "spmreport_exe": True,
            "tool_exe": True,
            "ok": True,
        }
        with (
            tempfile.TemporaryDirectory() as d,
            mock.patch.object(builder, "SRC", Path(d) / "source.zip"),
            mock.patch.object(builder, "pack", return_value=(600, "abc123")),
            mock.patch.object(builder, "remote") as remote,
            mock.patch.object(builder, "ps", return_value=(0, "ok")) as ps,
            mock.patch.object(builder, "result", return_value=report) as result,
            mock.patch.object(builder, "publish") as publish,
        ):
            remote.return_value.put_big.return_value = 0
            self.assertEqual(builder.main(["--build-only"]), 0)
            publish.assert_not_called()
            commands = "\n".join(call.args[0] for call in ps.call_args_list)
            self.assertNotIn("Remove-Item", commands)
            self.assertNotIn("C:\\spm\\W", commands)
            self.assertIn("-BuildOnly", commands)
            self.assertIn("-WorkRoot", commands)
            self.assertIn("if (Test-Path", commands)
            self.assertIn("exit 1", commands)
            destination = remote.return_value.put_big.call_args.args[1]
            self.assertNotEqual(destination, "C:/spm_src.zip")
            self.assertNotEqual(result.call_args.args[0], "C:\\spm\\W")

    def test_build_only_rejects_legacy_result(self):
        builder = load_builder()
        report = {
            "run_id": "abc123",
            "release": True,
            "installer": True,
            "spmreport_exe": True,
            "tool_exe": True,
            "ok": True,
        }
        with (
            tempfile.TemporaryDirectory() as d,
            mock.patch.object(builder, "SRC", Path(d) / "source.zip"),
            mock.patch.object(builder, "pack", return_value=(600, "abc123")),
            mock.patch.object(builder, "remote") as remote,
            mock.patch.object(builder, "ps", return_value=(0, "ok")),
            mock.patch.object(builder, "result", return_value=report),
            mock.patch.object(builder, "publish") as publish,
        ):
            remote.return_value.put_big.return_value = 0
            self.assertEqual(builder.main(["--build-only"]), 1)
            publish.assert_not_called()

    def test_legacy_release_still_requires_install_upgrade_before_publish(self):
        builder = load_builder()
        report = {
            "run_id": "abc123",
            "release": True,
            "installer": True,
            "install_ok": True,
            "upgrade_keeps_users": True,
            "spmreport_exe": True,
            "tool_exe": True,
            "no_license_msg": "未找到安装证书",
            "ok": True,
        }
        with (
            mock.patch.object(builder, "pack", return_value=(600, "abc123")),
            mock.patch.object(builder, "remote") as remote,
            mock.patch.object(builder, "ps", return_value=(0, "ok")) as ps,
            mock.patch.object(builder, "result", return_value=report) as result,
            mock.patch.object(builder, "publish", return_value=0) as publish,
            contextlib.redirect_stdout(io.StringIO()),
        ):
            remote.return_value.put_big.return_value = 0
            self.assertEqual(builder.main([]), 0)
            result.assert_called_once_with(r"C:\spm\W")
            publish.assert_called_once()
            self.assertNotIn("-BuildOnly", ps.call_args.args[0])
            report["upgrade_keeps_users"] = False
            publish.reset_mock()
            self.assertEqual(builder.main([]), 1)
            publish.assert_not_called()

    def test_build_only_unpack_failure_never_runs_builder(self):
        builder = load_builder()
        with (
            mock.patch.object(builder, "pack", return_value=(600, "abc123")),
            mock.patch.object(builder, "remote") as remote,
            mock.patch.object(
                builder, "ps", return_value=(1, "workspace already exists")
            ) as ps,
            mock.patch.object(builder, "result") as result,
            mock.patch.object(builder, "publish") as publish,
            contextlib.redirect_stdout(io.StringIO()),
        ):
            remote.return_value.put_big.return_value = 0
            self.assertEqual(builder.main(["--build-only"]), 1)
            self.assertEqual(ps.call_count, 1)
            result.assert_not_called()
            publish.assert_not_called()

    def test_result_read_failure_is_not_success(self):
        builder = load_builder()
        for response in ((1, ""), (0, "not json")):
            with (
                self.subTest(response=response),
                mock.patch.object(builder, "ps", return_value=response),
            ):
                self.assertIsNone(builder.result())

    def test_result_rejects_non_object_json(self):
        builder = load_builder()
        for value in ([], ["result"], "broken", 1, True, None):
            payload = base64.b64encode(json.dumps(value).encode()).decode()
            with (
                self.subTest(value=value),
                mock.patch.object(builder, "ps", return_value=(0, payload)),
            ):
                self.assertIsNone(builder.result())

    def test_build_only_requires_boolean_success(self):
        builder = load_builder()
        report = {
            "run_id": "abc123",
            "release": True,
            "installer": True,
            "build_only": True,
            "spmreport_exe": True,
            "tool_exe": True,
            "ok": "false",
        }
        with (
            mock.patch.object(builder, "pack", return_value=(600, "abc123")),
            mock.patch.object(builder, "remote") as remote,
            mock.patch.object(builder, "ps", return_value=(0, "ok")),
            mock.patch.object(builder, "result", return_value=report),
            mock.patch.object(builder, "publish") as publish,
            contextlib.redirect_stdout(io.StringIO()),
        ):
            remote.return_value.put_big.return_value = 0
            self.assertEqual(builder.main(["--build-only"]), 1)
            publish.assert_not_called()

    def test_result_reads_selected_workspace(self):
        builder = load_builder()
        payload = base64.b64encode(json.dumps({"ok": True}).encode()).decode()
        with mock.patch.object(builder, "ps", return_value=(0, payload)) as ps:
            self.assertEqual(builder.result("C:\\spm_build_123"), {"ok": True})
            self.assertIn(
                "C:\\spm_build_123\\out\\build_result.json",
                ps.call_args.args[0],
            )

    def test_powershell_exits_before_shared_install_and_gui(self):
        text = (ROOT / "tools/windows/build_wuying.ps1").read_text("utf-8-sig")
        self.assertIn("[switch]$BuildOnly", text)
        self.assertIn("[string]$WorkRoot", text)
        guard = text.index("if ($BuildOnly) {", text.index("installer missing"))
        install = text.index("Get-Process SPMReport")
        self.assertLess(guard, install)
        self.assertIn("Done", text[guard:install])
        self.assertIn("$r.build_only", text[guard:install])
        self.assertNotIn("C:\\spm\\W\\out\\build_result.json", text)

    def test_python_invocations_keep_argument_separator(self):
        text = (ROOT / "tools/windows/build_wuying.ps1").read_text("utf-8-sig")
        self.assertIn("& $Python -m venv .build-venv", text)
        self.assertIn("& $Python app/tools/license_tool.py", text)
        self.assertIn("& $Python patch_key.py", text)
        self.assertNotRegex(text, r"\$Python[^\s\r\n=]")

    def test_unknown_flags_fail_before_remote_work(self):
        builder = load_builder()
        with mock.patch.object(builder, "remote") as remote:
            with self.assertRaises(SystemExit):
                builder.main(["--build-onyl"])
            remote.assert_not_called()


if __name__ == "__main__":
    unittest.main()
