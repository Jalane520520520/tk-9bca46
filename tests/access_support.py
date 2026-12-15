import base64
import os
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from cryptography.hazmat.primitives import serialization

from spm_report import license as lic

A, B = "AAAA-1111-BBBB-2222", "CCCC-3333-DDDD-4444"


def tmp() -> Path:
    d = Path(tempfile.mkdtemp())
    return d


def pub_of(key) -> str:
    return base64.b64encode(
        key.public_key().public_bytes(
            serialization.Encoding.Raw, serialization.PublicFormat.Raw
        )
    ).decode()


def issue(
    key,
    customer="某某公司",
    machine=A,
    expires=None,
    serial="S0001",
    reset=False,
    issued="2026-01-01",
    **extra,
) -> dict:
    data = {
        "customer": customer,
        "machine": machine,
        "issued": issued,
        "expires": expires,
        "serial": serial,
    }
    if reset:
        data["reset_admin"] = True
    data.update(extra)
    data["signature"] = base64.b64encode(
        key.sign(lic.payload_bytes(data))
    ).decode()
    return data


class Isolated(unittest.TestCase):
    def setUp(self):
        self.pd, self.state = tmp(), tmp()
        env = mock.patch.dict(
            os.environ,
            {"ProgramData": str(self.pd), "SPM_STATE_DIR": str(self.state)},
        )
        env.start()
        self.addCleanup(env.stop)
        os.environ.pop("LOCALAPPDATA", None)
        for d in (self.pd, self.state):
            self.addCleanup(shutil.rmtree, d, True)
