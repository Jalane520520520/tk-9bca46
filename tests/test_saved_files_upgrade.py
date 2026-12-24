"""Ticket 59 item 3: the saved files got honest names; a PC that saved them under the old names keeps its certificate.

The old files below are written by hand, the way the version on client PCs wrote them (file name, "mac" key,
"spmid|" / "spmstate|" key labels). Windows is simulated as in test_pc_code_stable.py; every id is made up.
"""

import datetime
import hashlib
import hmac
import json
import unittest
from pathlib import Path

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from make_license import issue, pub_b64

from spm_report import license as lic
from tests.test_pc_code_stable import (
    GUID_A,
    UUID_A,
    Pc,
    expected_code,
)

D = datetime.date


def old_seal(label: str, pc_key: str, value: str) -> str:
    key = hashlib.sha256((label + pc_key).encode()).digest()
    return hmac.new(key, json.dumps(value).encode(), "sha256").hexdigest()


def write_old_uuid(pc: Pc) -> None:
    text = json.dumps(
        {"uuid": UUID_A, "mac": old_seal("spmid|", GUID_A, UUID_A)}
    )
    for folder in (pc.folder, Path(pc.program_data) / "SPMReport"):
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "machine_id.json").write_text(text, "utf-8")


def old_state_text(machine: str, day: str) -> str:
    return json.dumps(
        {"last_seen": day, "mac": old_seal("spmstate|", machine, day)}
    )


class UpgradedPcKeepsWhatItSaved(unittest.TestCase):
    def setUp(self):
        self.key = Ed25519PrivateKey.generate()
        self.pub = pub_b64(self.key)
        self.pc = Pc(GUID_A)
        self.code = expected_code(GUID_A + "|" + UUID_A)

    def put_certificate(self, **kw):
        (self.pc.folder / lic.LICENSE_NAME).write_text(
            json.dumps(issue(self.key, "测试", self.code, **kw)), "utf-8"
        )

    def saved_uuid_files(self):
        return [
            self.pc.folder / "pc_hardware_uuid.json",
            Path(self.pc.program_data) / "SPMReport" / "pc_hardware_uuid.json",
        ]

    def test_certificate_still_works_when_powershell_is_down_on_the_first_start(
        self,
    ):
        write_old_uuid(self.pc)
        self.put_certificate()
        ok, why = self.pc.check("timeout", self.key, self.pub)
        self.assertTrue(ok, why)
        self.assertEqual(self.pc.code("timeout"), self.code)

    def test_the_hardware_uuid_is_moved_to_the_new_name_and_the_old_files_are_gone(
        self,
    ):
        write_old_uuid(self.pc)
        self.put_certificate()
        self.pc.check("timeout", self.key, self.pub)
        for new in self.saved_uuid_files():
            body = json.loads(new.read_text("utf-8"))
            self.assertEqual(body["uuid"], UUID_A)
            self.assertEqual(sorted(body), ["seal", "uuid"])
            self.assertFalse((new.parent / "machine_id.json").exists())
        ok, why = self.pc.check(
            "timeout", self.key, self.pub
        )  # and the next start reads the new files
        self.assertTrue(ok, why)

    def test_a_start_with_powershell_answering_also_moves_it(self):
        write_old_uuid(self.pc)
        self.pc.code(UUID_A)
        for new in self.saved_uuid_files():
            self.assertTrue(new.exists())
            self.assertFalse((new.parent / "machine_id.json").exists())

    def test_the_last_seen_date_is_moved_and_still_stops_a_clock_turned_back(
        self,
    ):
        self.put_certificate(expires="2026-06-01")
        text = old_state_text(self.code, "2026-07-01")
        self.pc.registry["state"] = text
        for folder in (
            self.pc.folder,
            Path(self.pc.program_data) / "SPMReport",
        ):
            folder.mkdir(parents=True, exist_ok=True)
            (folder / "license_state.json").write_text(text, "utf-8")
        ok, _why = self.pc.check(
            UUID_A, self.key, self.pub, today=D(2026, 5, 1)
        )
        self.assertFalse(ok)
        for folder in (
            self.pc.folder,
            Path(self.pc.program_data) / "SPMReport",
        ):
            self.assertFalse((folder / "license_state.json").exists())
            body = json.loads((folder / "last_seen.json").read_text("utf-8"))
            self.assertEqual(body["last_seen"], "2026-07-01")
            self.assertEqual(sorted(body), ["last_seen", "seal"])
        self.assertEqual(
            sorted(json.loads(self.pc.registry["state"])), ["last_seen", "seal"]
        )
        self.assertFalse(  # still refused on the next start, reading only the new files
            self.pc.check(UUID_A, self.key, self.pub, today=D(2026, 5, 2))[0]
        )

    def test_old_files_from_another_pc_are_not_moved_and_not_trusted(self):
        other_guid = "99999999-aaaa-4bbb-8ccc-000000000000"
        text = json.dumps(
            {"uuid": UUID_A, "mac": old_seal("spmid|", other_guid, UUID_A)}
        )
        (self.pc.folder / "machine_id.json").write_text(text, "utf-8")
        self.pc.code("timeout")
        self.assertTrue((self.pc.folder / "machine_id.json").exists())
        self.assertFalse(self.saved_uuid_files()[0].exists())


if __name__ == "__main__":
    unittest.main()
