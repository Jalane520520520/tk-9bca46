"""The anti-rollback watermark MAC key is sha256('spmstate|' + machine code); the machine code is shown
on screen and written to a plain file, so anyone can compute a valid MAC for any date."""
import hashlib
import hmac
import json
from pathlib import Path

from spm_report import license as lic

M = "AAAA-1111-BBBB-2222"


def test_watermark_mac_cannot_be_computed_from_public_values(tmp_path):
    lic._write_state(tmp_path, M, "2026-06-01")
    genuine = json.loads((tmp_path / lic.STATE_NAME).read_text())
    # attacker knows only the machine code (displayed in the licence popup / 机器码.txt)
    key = hashlib.sha256(("spmstate|" + M).encode()).digest()
    forged_mac = hmac.new(key, json.dumps("2030-01-01").encode(), "sha256").hexdigest()
    assert forged_mac != lic._mac(M, "2030-01-01"), "attacker computed a valid MAC for an arbitrary date with public data only"
