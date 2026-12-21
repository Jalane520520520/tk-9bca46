"""Non-Windows seal: repeating-key XOR, key file beside the data, no MAC."""
import base64
import json

import pytest

from spm_report import auth, secret


def test_sealed_accounts_can_be_forged_and_still_unseal(tmp_path, monkeypatch):
    monkeypatch.setattr(secret, "is_windows", lambda: False)
    users = tmp_path / "users.json"
    auth.set_password("admin", "real-pass-1", role="admin", path=users)
    outer = json.loads(users.read_text("utf-8"))
    key = (tmp_path / secret._KEY_FILE).read_bytes()  # the key sits next to the data, readable
    # attacker: decrypt, change the admin hash to a known password, re-seal with the same key. No secret needed.
    plain = json.loads(secret.unprotect(outer["sealed"], tmp_path))
    forged = auth.load.__globals__["_hash"]("attacker-pass", bytes.fromhex(plain["users"]["admin"]["salt"]))
    plain["users"]["admin"]["hash"] = forged
    data = json.dumps(plain).encode()
    blob = "dev:" + base64.b64encode(bytes(b ^ key[i % len(key)] for i, b in enumerate(data))).decode()
    users.write_text(json.dumps({"sealed": blob}))
    assert auth.verify("admin", "attacker-pass", users) is None, "forged sealed blob accepted: attacker password works"


def test_bit_flip_without_key_is_not_silently_accepted(tmp_path, monkeypatch):
    monkeypatch.setattr(secret, "is_windows", lambda: False)
    blob = secret.protect("hello-secret", tmp_path)
    raw = bytearray(base64.b64decode(blob[4:]))
    raw[0] ^= 0x01  # malleable stream cipher: flips exactly one plaintext bit, no MAC to notice
    out = "dev:" + base64.b64encode(bytes(raw)).decode()
    with pytest.raises(Exception):
        secret.unprotect(out, tmp_path)
