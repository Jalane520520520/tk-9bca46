import base64
import datetime
import hashlib
import json
import os
import shutil
import sys
import types
import unittest
from pathlib import Path
from unittest import mock

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from spm_report import license as lic
from spm_report import pc_identity as identity
from spm_report.sealed import seal
from tests.access_support import A, B, Isolated, pub_of, tmp


class MachineCode(unittest.TestCase):
    def test_groups_of_four_upper_case_joined_by_dashes(self):
        self.assertEqual(
            identity._fmt("abcdef0123456789zzzz"), "ABCD-EF01-2345-6789"
        )
        self.assertEqual(identity._fmt("abcdef0123456789", 2), "ABCD-EF01")

    def test_the_code_is_hashed_from_the_hardware_id_and_cached_for_the_run(
        self,
    ):
        with (
            mock.patch.object(identity, "_CODE", None),
            mock.patch.object(
                identity,
                "read_identity",
                return_value=identity.Identity("hw-1", "", ""),
            ) as raw,
        ):
            code = identity.machine_code()
            self.assertEqual(
                code, identity._fmt(hashlib.sha256(b"SPM-v1|hw-1").hexdigest())
            )
            self.assertRegex(code, r"^[0-9A-F]{4}(-[0-9A-F]{4}){3}$")
            self.assertEqual(identity.machine_code(), code)
            raw.assert_called_once()
        with (
            mock.patch.object(identity, "_CODE", None),
            mock.patch.object(
                identity,
                "read_identity",
                return_value=identity.Identity("hw-2", "", ""),
            ),
        ):
            self.assertNotEqual(identity.machine_code(), code)

    def test_on_a_mac_it_is_the_hardware_uuid_in_lower_case(self):
        out = types.SimpleNamespace(
            stdout='  | "IOPlatformUUID" = "ABCDEF01-2345-6789-ABCD-EF0123456789"\n'
        )
        with (
            mock.patch.object(sys, "platform", "darwin"),
            mock.patch.object(
                identity.subprocess, "run", return_value=out
            ) as run,
        ):
            self.assertEqual(
                identity.raw_machine_id(),
                "abcdef01-2345-6789-abcd-ef0123456789",
            )
        self.assertEqual(
            run.call_args.args[0],
            ["ioreg", "-rd1", "-c", "IOPlatformExpertDevice"],
        )
        self.assertEqual(run.call_args.kwargs["timeout"], 10)

    def test_on_a_mac_without_a_uuid_or_with_a_failing_tool_there_is_no_id(
        self,
    ):
        # ticket 31: no shared "unknown" id any more; an empty id means no machine code
        with mock.patch.object(sys, "platform", "darwin"):
            with mock.patch.object(
                identity.subprocess,
                "run",
                return_value=types.SimpleNamespace(stdout="nothing"),
            ):
                self.assertEqual(identity.raw_machine_id(), "")
            with mock.patch.object(
                identity.subprocess, "run", side_effect=OSError
            ):
                self.assertEqual(identity.raw_machine_id(), "")
            with mock.patch.object(
                identity.subprocess,
                "run",
                return_value=types.SimpleNamespace(
                    stdout='"IOPlatformUUID" = "short"'
                ),
            ):
                self.assertEqual(identity.raw_machine_id(), "")

    def test_on_linux_the_first_readable_machine_id_file_wins(self):
        seen = []

        def read(self, *a, **k):
            seen.append(
                self.as_posix()
            )  # a Windows Path spells it with backslashes
            if self.as_posix() == "/etc/machine-id":
                raise OSError
            return "  dbus-id-1\n"

        with (
            mock.patch.object(sys, "platform", "linux"),
            mock.patch.object(Path, "read_text", read),
        ):
            self.assertEqual(identity.raw_machine_id(), "dbus-id-1")
        self.assertEqual(seen, ["/etc/machine-id", "/var/lib/dbus/machine-id"])
        with (
            mock.patch.object(sys, "platform", "linux"),
            mock.patch.object(
                Path, "read_text", lambda self, *a, **k: "first\n"
            ),
        ):
            self.assertEqual(identity.raw_machine_id(), "first")

    def test_on_linux_without_any_id_file_the_network_address_is_used(self):
        with (
            mock.patch.object(sys, "platform", "linux"),
            mock.patch.object(Path, "read_text", side_effect=OSError),
            mock.patch("uuid.getnode", return_value=123456789),
        ):
            self.assertEqual(identity.raw_machine_id(), "123456789")

    def fake_winreg(self, guid="ABCD-GUID", fail=False):
        mod = types.ModuleType("winreg")
        mod.HKEY_LOCAL_MACHINE, mod.KEY_READ, mod.KEY_WOW64_64KEY = (
            "HKLM",
            1,
            256,
        )
        mod.calls = []

        def open_key(root, sub, res, access):
            mod.calls.append((root, sub, res, access))
            if fail:
                raise OSError
            return "key"

        mod.OpenKey = open_key
        mod.QueryValueEx = lambda k, name: (guid, 1)
        return mod

    def test_on_windows_the_machine_guid_and_the_board_uuid_are_both_used_in_lower_case(
        self,
    ):
        reg = self.fake_winreg("ABCD-GUID")
        out = types.SimpleNamespace(
            stdout="  AAAAAAAA-BBBB-CCCC-DDDD-EEEEEEEEEEEE \n"
        )
        with (
            mock.patch.object(sys, "platform", "win32"),
            mock.patch.dict(sys.modules, {"winreg": reg}),
            mock.patch.object(
                identity.subprocess, "run", return_value=out
            ) as run,
        ):
            self.assertEqual(
                identity.raw_machine_id(),
                "abcd-guid|aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee",
            )
        self.assertEqual(
            reg.calls,
            [("HKLM", r"SOFTWARE\Microsoft\Cryptography", 0, 1 | 256)],
        )
        args = run.call_args.args[0]
        self.assertEqual(args[:3], ["powershell", "-NoProfile", "-Command"])
        self.assertIn("Win32_ComputerSystemProduct", args[3])
        self.assertEqual(
            (
                run.call_args.kwargs["timeout"],
                run.call_args.kwargs["creationflags"],
            ),
            (20, 0x08000000),
        )

    def test_a_board_uuid_that_is_all_zero_or_all_f_or_malformed_is_left_out(
        self,
    ):
        for text in (
            "00000000-0000-0000-0000-000000000000",
            "FFFFFFFF-FFFF-FFFF-FFFF-FFFFFFFFFFFF",
            "not a uuid",
            "",
            "ABC",
            "AAAAAAAA-BBBB-CCCC-DDDD-EEEEEEEEEEEE-1",
        ):
            with (
                self.subTest(text=text),
                mock.patch.object(sys, "platform", "win32"),
                mock.patch.dict(
                    sys.modules, {"winreg": self.fake_winreg("g1")}
                ),
                mock.patch.object(
                    identity.subprocess,
                    "run",
                    return_value=types.SimpleNamespace(stdout=text),
                ),
            ):
                self.assertEqual(identity.raw_machine_id(), "g1")

    def test_a_32_hex_board_uuid_without_dashes_is_accepted(self):
        with (
            mock.patch.object(sys, "platform", "win32"),
            mock.patch.dict(
                sys.modules, {"winreg": self.fake_winreg(fail=True)}
            ),
            mock.patch.object(
                identity.subprocess,
                "run",
                return_value=types.SimpleNamespace(stdout="a" * 32),
            ),
        ):
            self.assertEqual(identity.raw_machine_id(), "a" * 32)

    def test_on_windows_when_both_fail_there_is_no_id(self):
        with (
            mock.patch.object(sys, "platform", "win32"),
            mock.patch.dict(
                sys.modules, {"winreg": self.fake_winreg(fail=True)}
            ),
            mock.patch.object(identity.subprocess, "run", side_effect=OSError),
        ):
            self.assertEqual(identity.raw_machine_id(), "")


class Signing(unittest.TestCase):
    def test_the_signed_text_is_the_five_fields_sorted_and_compact(self):
        data = {
            "customer": "某某公司",
            "machine": A,
            "issued": "2026-01-01",
            "expires": "2027-01-01",
            "serial": "S1",
            "signature": "x",
            "extra": 1,
        }
        self.assertEqual(
            lic.payload_bytes(data).decode("utf-8"),
            '{"customer":"某某公司","expires":"2027-01-01","issued":"2026-01-01","machine":"%s","serial":"S1"}'
            % A,
        )

    def test_missing_fields_are_written_as_null_and_the_reset_flag_only_when_true(
        self,
    ):
        self.assertEqual(
            lic.payload_bytes({}).decode(),
            '{"customer":null,"expires":null,"issued":null,"machine":null,"serial":null}',
        )
        self.assertNotIn(
            "reset_admin", lic.payload_bytes({"reset_admin": False}).decode()
        )
        self.assertNotIn(
            "reset_admin", lic.payload_bytes({"reset_admin": 0}).decode()
        )
        self.assertEqual(
            lic.payload_bytes({"reset_admin": True}).decode(),
            '{"customer":null,"expires":null,"issued":null,"machine":null,"reset_admin":true,"serial":null}',
        )

    def test_a_signature_is_good_only_for_the_same_text_and_the_same_key(self):
        key = Ed25519PrivateKey.generate()
        sig = base64.b64encode(key.sign(b"hello")).decode()
        self.assertTrue(lic._verify(sig, b"hello", pub_of(key)))
        self.assertFalse(lic._verify(sig, b"hellO", pub_of(key)))
        self.assertFalse(
            lic._verify(sig, b"hello", pub_of(Ed25519PrivateKey.generate()))
        )
        self.assertFalse(lic._verify("%%%not-base64", b"hello", pub_of(key)))
        self.assertFalse(lic._verify("", b"hello", pub_of(key)))
        self.assertFalse(
            lic._verify(sig, b"hello", base64.b64encode(b"short").decode())
        )

    def test_without_a_key_given_the_one_built_into_the_program_decides(self):
        key = Ed25519PrivateKey.generate()
        sig = base64.b64encode(key.sign(b"hello")).decode()
        self.assertFalse(lic._verify(sig, b"hello", None))
        self.assertFalse(lic._verify(sig, b"hello", ""))
        self.assertEqual(len(base64.b64decode(lic.PUBLIC_KEY_B64)), 32)


class LastSeenState(Isolated):
    def setUp(self):
        super().setUp()
        self.folder = tmp()
        self.addCleanup(shutil.rmtree, self.folder, True)

    def test_the_two_places_are_the_program_folder_and_programdata(self):
        self.assertEqual(
            lic._state_paths(self.folder),
            [
                self.folder / "license_state.json",
                self.pd / "SPMReport" / "license_state.json",
            ],
        )
        os.environ.pop("ProgramData")
        self.assertEqual(
            lic._state_paths(self.folder), [self.folder / "license_state.json"]
        )

    def test_the_check_value_depends_on_machine_and_date(self):
        m = seal(lic.LAST_SEEN, A, "2026-01-01")
        self.assertRegex(m, r"^[0-9a-f]{64}$")
        self.assertEqual(m, seal(lic.LAST_SEEN, A, "2026-01-01"))
        self.assertNotEqual(m, seal(lic.LAST_SEEN, B, "2026-01-01"))
        self.assertNotEqual(m, seal(lic.LAST_SEEN, A, "2026-01-02"))

    def test_what_is_written_is_read_back_from_either_place(self):
        lic.write_last_seen(
            self.folder, A, datetime.date.fromisoformat("2026-03-04")
        )
        self.assertEqual(
            lic.read_last_seen(self.folder, A, None),
            datetime.date.fromisoformat("2026-03-04"),
        )
        (self.folder / "license_state.json").unlink()
        self.assertEqual(
            lic.read_last_seen(self.folder, A, None),
            datetime.date.fromisoformat("2026-03-04"),
        )
        self.assertIsNone(lic.read_last_seen(self.folder, B, None))

    @mock.patch.object(
        sys, "platform", "linux"
    )  # the two files only; the registry copy has its own tests below
    def test_the_latest_good_date_wins_and_edited_or_broken_records_are_ignored(
        self,
    ):
        lic.write_last_seen(
            self.folder, A, datetime.date.fromisoformat("2026-03-04")
        )
        pd_file = self.pd / "SPMReport" / "license_state.json"
        pd_file.write_text(
            json.dumps({"last_seen": "2026-09-09", "mac": "forged"}), "utf-8"
        )
        self.assertEqual(
            lic.read_last_seen(self.folder, A, None),
            datetime.date.fromisoformat("2026-03-04"),
        )
        pd_file.write_text(
            json.dumps(
                {
                    "last_seen": "2026-05-05",
                    "mac": seal(lic.LAST_SEEN, A, "2026-05-05"),
                }
            ),
            "utf-8",
        )
        self.assertEqual(
            lic.read_last_seen(self.folder, A, None),
            datetime.date.fromisoformat("2026-05-05"),
        )
        (self.folder / "license_state.json").write_text("garbage", "utf-8")
        pd_file.write_text("{}", "utf-8")
        self.assertIsNone(lic.read_last_seen(self.folder, A, None))

    def test_a_missing_folder_does_not_stop_the_write_and_missing_parents_are_made(
        self,
    ):
        lic.write_last_seen(
            self.folder / "not" / "there",
            A,
            datetime.date.fromisoformat("2026-01-01"),
        )
        self.assertTrue((self.pd / "SPMReport" / "license_state.json").exists())
        body = json.loads(
            (self.pd / "SPMReport" / "license_state.json").read_text("utf-8")
        )
        self.assertEqual(
            body,
            {
                "last_seen": "2026-01-01",
                "mac": seal(lic.LAST_SEEN, A, "2026-01-01"),
            },
        )

    def test_the_machine_code_note_is_written_with_a_line_end_and_a_missing_folder_is_ignored(
        self,
    ):
        lic._write_code_file(self.folder, "请发给供应商")
        self.assertEqual(
            (self.folder / "机器码.txt").read_text(
                "utf-8"
            ),  # Windows writes the line end as CR LF
            "请发给供应商\n",
        )
        lic._write_code_file(self.folder / "gone", "x")

    def test_off_windows_the_registry_is_not_used(self):
        reg = self.fake_reg("stored-text")
        with (
            mock.patch.object(sys, "platform", "linux"),
            mock.patch.dict(sys.modules, {"winreg": reg}),
        ):
            self.assertIsNone(lic._reg_read())
            self.assertIsNone(lic._reg_write("x"))
        self.assertEqual(reg.calls, [])

    def fake_reg(self, value="v", fail=False):
        mod = types.ModuleType("winreg")
        mod.HKEY_CURRENT_USER, mod.REG_SZ = "HKCU", 1
        mod.calls = []

        def open_key(root, sub):
            mod.calls.append(("open", root, sub))
            if fail:
                raise OSError
            return "k"

        mod.OpenKey = open_key
        mod.QueryValueEx = lambda k, name: (
            (value, 1) if name == "state" else (_ for _ in ()).throw(OSError())
        )

        def create(root, sub):
            mod.calls.append(("create", root, sub))
            if fail:
                raise OSError
            return "k2"

        mod.CreateKey = create
        mod.SetValueEx = lambda k, name, res, typ, text: mod.calls.append(
            ("set", k, name, res, typ, text)
        )
        return mod

    def test_on_windows_the_registry_gets_a_third_copy(self):
        reg = self.fake_reg("stored-text")
        with (
            mock.patch.object(sys, "platform", "win32"),
            mock.patch.dict(sys.modules, {"winreg": reg}),
        ):
            self.assertEqual(lic._reg_read(), "stored-text")
            lic._reg_write("new-text")
        self.assertEqual(
            reg.calls,
            [
                ("open", "HKCU", r"Software\SPMReport"),
                ("create", "HKCU", r"Software\SPMReport"),
                ("set", "k2", "state", 0, 1, "new-text"),
            ],
        )

    def test_on_windows_a_registry_error_is_swallowed(self):
        reg = self.fake_reg(fail=True)
        with (
            mock.patch.object(sys, "platform", "win32"),
            mock.patch.dict(sys.modules, {"winreg": reg}),
        ):
            self.assertIsNone(lic._reg_read())
            self.assertIsNone(lic._reg_write("x"))

    def test_the_registry_copy_counts_when_reading_and_is_written_with_the_files(
        self,
    ):
        body = json.dumps(
            {
                "last_seen": "2026-12-12",
                "mac": seal(lic.LAST_SEEN, A, "2026-12-12"),
            }
        )
        reg = self.fake_reg(body)
        with (
            mock.patch.object(sys, "platform", "win32"),
            mock.patch.dict(sys.modules, {"winreg": reg}),
        ):
            self.assertEqual(
                lic.read_last_seen(self.folder, A, None),
                datetime.date.fromisoformat("2026-12-12"),
            )
            lic.write_last_seen(
                self.folder, A, datetime.date.fromisoformat("2026-01-01")
            )
        self.assertIn(
            (
                "set",
                "k2",
                "state",
                0,
                1,
                json.dumps(
                    {
                        "last_seen": "2026-01-01",
                        "mac": seal(lic.LAST_SEEN, A, "2026-01-01"),
                    }
                ),
            ),
            reg.calls,
        )


if __name__ == "__main__":
    unittest.main()
