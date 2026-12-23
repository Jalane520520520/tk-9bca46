"""Two simultaneous uses of ONE reset certificate: the 'already used' check is read-then-write with no lock."""
import base64
import threading
import time

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives import serialization

from spm_report import auth, license as lic

M = "AAAA-1111-BBBB-2222"


def _cert(key):
    d = {"customer": "x", "machine": M, "issued": "2026-01-01", "expires": None,
         "serial": "R1", "reset_admin": True}
    d["signature"] = base64.b64encode(key.sign(lic.payload_bytes(d))).decode()
    import json
    return json.dumps(d).encode()


def test_one_reset_certificate_cannot_be_used_twice_even_concurrently(tmp_path, monkeypatch):
    monkeypatch.setenv("SPM_STATE_DIR", str(tmp_path / "s"))
    key = Ed25519PrivateKey.generate()
    pub = base64.b64encode(key.public_key().public_bytes(
        serialization.Encoding.Raw, serialization.PublicFormat.Raw)).decode()
    users = tmp_path / "users.json"
    auth.set_password("admin", "old-pass-1", role="admin", path=users)
    raw = _cert(key)
    real = auth.set_password
    gate = threading.Barrier(2, timeout=5)

    def slow_set_password(*a, **k):  # only widens the window between the check and the write
        try:
            gate.wait()
        except threading.BrokenBarrierError:
            pass
        return real(*a, **k)

    monkeypatch.setattr(auth, "set_password", slow_set_password)
    results = []

    def use(pw):
        try:
            results.append(("ok", auth.reset_with_certificate(raw, pw, users, M, pub)))
        except ValueError as e:
            results.append(("refused", str(e)))

    ts = [threading.Thread(target=use, args=(p,)) for p in ("first-pass-1", "second-pass-2")]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert sorted(r[0] for r in results) == ["ok", "refused"], f"certificate R1 used twice: {results}"
