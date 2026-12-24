"""Ticket 31: on Windows the machine code must not change when PowerShell is slow, blocked or missing.

Windows is simulated: sys.platform, winreg and subprocess.run are replaced. All ids below are made up.
"""

import hashlib
import json
import os
import subprocess
import sys
import tempfile
import types
import unittest
from contextlib import contextmanager
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from make_license import issue, pub_b64

from spm_report import license as lic
from spm_report import pc_identity as identity

GUID_A = "11111111-aaaa-4bbb-8ccc-222222222222"
UUID_A = "33333333-4444-5555-6666-777777777777"
GUID_B = "99999999-aaaa-4bbb-8ccc-000000000000"
UUID_B = "88888888-4444-5555-6666-777777777777"


def expected_code(raw: str) -> str:
    return "-".join(
        hashlib.sha256(("SPM-v1|" + raw).encode()).hexdigest()[
            i * 4 : i * 4 + 4
        ]
        for i in range(4)
    ).upper()


def fake_winreg(guid, store=None):
    store = {} if store is None else store
    m = types.SimpleNamespace(
        HKEY_LOCAL_MACHINE="HKLM",
        HKEY_CURRENT_USER="HKCU",
        KEY_READ=1,
        KEY_WOW64_64KEY=2,
        REG_SZ=1,
    )

    def open_key(root, path, *a):
        if root == "HKLM":
            if guid is None:
                raise FileNotFoundError(path)
            return ("HKLM", path)
        if "state" not in store:
            raise FileNotFoundError(path)
        return ("HKCU", path)

    def query(key, name):
        return (guid if key[0] == "HKLM" else store["state"], 1)

    def set_value(key, name, _r, _t, text):
        store[name] = text

    m.OpenKey, m.QueryValueEx, m.CreateKey, m.SetValueEx = (
        open_key,
        query,
        lambda root, path: (root, path),
        set_value,
    )
    return m


def powershell(answer):
    """answer: a uuid string, "timeout", "missing" (powershell.exe not found / blocked), or any other text."""

    def run(cmd, **kw):
        if answer == "timeout":
            raise subprocess.TimeoutExpired(cmd, kw.get("timeout", 20))
        if answer == "missing":
            raise FileNotFoundError("powershell")
        return types.SimpleNamespace(stdout=answer + "\r\n", returncode=0)

    return run


class Pc:
    """One simulated Windows PC: its own MachineGuid, its own install folder and ProgramData."""

    def __init__(self, guid, folder=None, program_data=None):
        self.guid = guid
        self.folder = Path(folder or tempfile.mkdtemp())
        self.program_data = program_data or tempfile.mkdtemp()
        self.registry = {}  # HKCU\\Software\\SPMReport as it stands between starts

    @contextmanager
    def run(self, ps):
        identity.forget_machine_code()
        with (
            mock.patch.object(identity.sys, "platform", "win32"),
            mock.patch.dict(
                sys.modules, {"winreg": fake_winreg(self.guid, self.registry)}
            ),
            mock.patch.object(identity.subprocess, "run", powershell(ps)),
            mock.patch.object(identity, "ROOT", self.folder),
            mock.patch.dict(os.environ, {"ProgramData": self.program_data}),
        ):
            try:
                yield
            finally:
                identity.forget_machine_code()

    def code(self, ps):
        with self.run(ps):
            return lic.machine_code()

    def check(self, ps, key, pub, **kw):
        with self.run(ps):
            return lic.check(self.folder, public_key_b64=pub, **kw)


class MachineCodeStableTest(unittest.TestCase):
    def setUp(self):
        self.key = Ed25519PrivateKey.generate()
        self.pub = pub_b64(self.key)

    def licensed_pc(self, guid=GUID_A, uuid=UUID_A):
        """A PC that was licensed while healthy: certificate in its folder, code read with PowerShell answering."""
        pc = Pc(guid)
        healthy = pc.code(uuid)
        (pc.folder / lic.LICENSE_NAME).write_text(
            json.dumps(issue(self.key, "测试", healthy), ensure_ascii=False),
            "utf-8",
        )
        return pc, healthy

    def test_healthy_pc_code_is_the_same_as_before(self):
        # the code is still the hash of "MachineGuid|UUID" (lower case), so certificates already issued stay valid
        self.assertEqual(
            Pc(GUID_A).code(UUID_A), expected_code(GUID_A + "|" + UUID_A)
        )
        self.assertEqual(
            Pc(GUID_A.upper()).code(UUID_A.upper()),
            expected_code(GUID_A + "|" + UUID_A),
        )

    def test_certificate_keeps_working_when_powershell_is_slow_blocked_or_broken(
        self,
    ):
        for ps in (
            "timeout",
            "missing",
            "",
            "Get-CimInstance : access denied",
            "FFFFFFFF-FFFF-FFFF-FFFF-FFFFFFFFFFFF",
        ):
            pc, healthy = self.licensed_pc()
            ok, why = pc.check(ps, self.key, self.pub)
            self.assertTrue(ok, f"{ps!r}: {why}")
            self.assertEqual(pc.code(ps), healthy, ps)

    def test_certificate_works_after_powershell_fails_again_and_again(self):
        pc, _healthy = self.licensed_pc()
        for ps in ("timeout", UUID_A, "missing", "timeout"):
            self.assertTrue(pc.check(ps, self.key, self.pub)[0], ps)

    def test_other_pc_is_still_refused_while_powershell_is_down(self):
        pc_a, _code_a = self.licensed_pc()
        pc_b = Pc(GUID_B)
        pc_b.code(UUID_B)  # B was healthy once too
        (pc_b.folder / lic.LICENSE_NAME).write_bytes(
            (pc_a.folder / lic.LICENSE_NAME).read_bytes()
        )  # A's certificate copied to B
        for ps in ("timeout", "missing", UUID_B):
            ok, why = pc_b.check(ps, self.key, self.pub)
            self.assertFalse(ok, ps)
            self.assertIn(lic.M_OTHER, why)

    def test_saved_value_copied_to_another_pc_gives_no_way_in(self):
        pc_a, code_a = self.licensed_pc()
        # an attacker copies everything A saved (install folder and ProgramData) and A's certificate onto B
        pc_b = Pc(GUID_B)
        for src, dst in (
            (pc_a.folder, pc_b.folder),
            (Path(pc_a.program_data), Path(pc_b.program_data)),
        ):
            for f in src.rglob("*"):
                if f.is_file():
                    t = dst / f.relative_to(src)
                    t.parent.mkdir(parents=True, exist_ok=True)
                    t.write_bytes(f.read_bytes())
        self.assertNotEqual(pc_b.code("timeout"), code_a)
        ok, why = pc_b.check("timeout", self.key, self.pub)
        self.assertFalse(ok)
        self.assertIn(lic.M_OTHER, why)

    def test_edited_saved_value_gives_no_way_in(self):
        pc_a, code_a = self.licensed_pc()
        pc_b = Pc(
            GUID_B
        )  # B has no saved value of its own; the attacker writes one that says "A's uuid"
        for root in (pc_b.folder, Path(pc_b.program_data) / "SPMReport"):
            root.mkdir(parents=True, exist_ok=True)
            (root / "pc_hardware_uuid.json").write_text(
                json.dumps({"uuid": UUID_A, "seal": "0" * 64}), "utf-8"
            )
        self.assertNotEqual(pc_b.code("timeout"), code_a)
        # and on A itself an edited value is not used: the code falls back to the guid-only form, not the edited one
        for root in (pc_a.folder, Path(pc_a.program_data) / "SPMReport"):
            p = root / "pc_hardware_uuid.json"
            if p.exists():
                d = json.loads(p.read_text("utf-8"))
                d["uuid"] = UUID_B
                p.write_text(json.dumps(d), "utf-8")
        self.assertNotEqual(pc_a.code("timeout"), code_a)
        self.assertNotEqual(
            pc_a.code("timeout"), expected_code(GUID_A + "|" + UUID_B)
        )

    def test_live_hardware_id_always_wins_over_the_saved_one(self):
        # same MachineGuid (a cloned disk) but another motherboard answering: refused, the saved value is not used
        pc, _code = self.licensed_pc()
        ok, why = pc.check(UUID_B, self.key, self.pub)
        self.assertFalse(ok)
        self.assertIn(lic.M_OTHER, why)

    def test_expired_certificate_is_still_refused_while_powershell_is_down(
        self,
    ):
        pc = Pc(GUID_A)
        code = pc.code(UUID_A)
        (pc.folder / lic.LICENSE_NAME).write_text(
            json.dumps(issue(self.key, "测试", code, expires="2026-01-02")),
            "utf-8",
        )
        import datetime

        ok, why = pc.check(
            "timeout", self.key, self.pub, today=datetime.date(2026, 1, 5)
        )
        self.assertFalse(ok)
        self.assertIn("已过期", why)

    def test_known_trade_full_copy_of_the_windows_install_with_powershell_down_is_accepted(
        self,
    ):
        # THE TRADE (owner decides): a disk image / VM copy keeps MachineGuid and the saved UUID. On other hardware
        # with PowerShell answering it is refused (test above); with PowerShell down it is accepted, like the original PC.
        pc_a, _code_a = self.licensed_pc()
        clone = Pc(
            pc_a.guid,
            folder=tempfile.mkdtemp(),
            program_data=tempfile.mkdtemp(),
        )
        for src, dst in (
            (pc_a.folder, clone.folder),
            (Path(pc_a.program_data), Path(clone.program_data)),
        ):
            for f in src.rglob("*"):
                if f.is_file():
                    t = dst / f.relative_to(src)
                    t.parent.mkdir(parents=True, exist_ok=True)
                    t.write_bytes(f.read_bytes())
        self.assertTrue(clone.check("timeout", self.key, self.pub)[0])
        self.assertFalse(
            clone.check(UUID_B, self.key, self.pub)[0]
        )  # other hardware, PowerShell working: refused

    def test_known_limit_first_start_needs_one_good_powershell_answer(self):
        # nothing was saved yet (older version, never started healthy): with PowerShell down the code is the guid-only form
        pc = Pc(GUID_A)
        self.assertEqual(pc.code("timeout"), expected_code(GUID_A))

    def test_known_limit_unreadable_machine_guid_changes_the_code(self):
        # Decided 2026-12-19 (ticket 59 item 2): kept as it is. The saved UUID is sealed with the MachineGuid, so when
        # the registry read fails but PowerShell answers, the code is the hardware-only form, not the issued one.
        # Refusing instead would lock out a PC that was issued that hardware-only code.
        healthy = Pc(GUID_A).code(UUID_A)
        broken = Pc(None).code(UUID_A)
        self.assertEqual(broken, expected_code(UUID_A))
        self.assertNotEqual(broken, healthy)

    def test_nothing_readable_gives_no_code_and_no_certificate_request(self):
        pc = Pc(None)
        with pc.run("missing"), self.assertRaises(lic.PcCodeUnreadable):
            lic.machine_code()
        ok, why = pc.check("missing", self.key, self.pub)
        self.assertFalse(ok)
        self.assertEqual(why, lic.M_UNREADABLE)
        self.assertFalse((pc.folder / lic.CODE_NAME).exists())

    def test_nothing_readable_does_not_accept_a_certificate_for_an_empty_code(
        self,
    ):
        pc = Pc(None)
        (pc.folder / lic.LICENSE_NAME).write_text(
            json.dumps(issue(self.key, "测试", "")), "utf-8"
        )
        ok, why = pc.check("missing", self.key, self.pub)
        self.assertFalse(ok)
        self.assertEqual(why, lic.M_UNREADABLE)
        src = pc.folder / lic.LICENSE_NAME
        with pc.run("missing"):
            ok, msg = lic.import_license(src, pc.folder / "x", self.pub)
        self.assertFalse(ok)
        self.assertEqual(msg, lic.M_UNREADABLE)
        with pc.run("missing"), self.assertRaises(ValueError):
            lic.check_reset(
                json.dumps(
                    issue(self.key, "测试", "", reset_admin=True)
                ).encode(),
                None,
                self.pub,
            )

    def test_two_pcs_with_nothing_readable_do_not_share_a_code(self):
        for _ in range(
            2
        ):  # no code at all, so no code that two PCs could share
            with (
                Pc(None).run("missing"),
                self.assertRaises(lic.PcCodeUnreadable),
            ):
                lic.machine_code()


if __name__ == "__main__":
    unittest.main()
