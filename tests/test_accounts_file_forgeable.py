"""Anyone who can run the app's own code as the same user can write an accounts file that makes
'op' an Admin: the seal (secret.protect) uses no secret the attacker lacks (Windows: DPAPI user scope,
no entropy; here: the dev backend, which is the same shape)."""

import json
import pathlib
import tempfile

from spm_report import auth, secret


def test_operator_cannot_mint_admin():
    d = pathlib.Path(tempfile.mkdtemp())
    path = d / "users.json"
    auth.set_password("admin", "admin-pw-1", role="admin", path=path)
    auth.set_password("op", "op-pw-123", role="operator", path=path)
    # attacker: knows only op's password. Reads the file with the app's own unprotect, edits, seals again.
    data = json.loads(
        secret.unprotect(json.loads(path.read_text())["sealed"], d)
    )
    data["users"]["op"]["role"] = "admin"
    path.write_text(json.dumps({"sealed": secret.protect(json.dumps(data), d)}))
    assert auth.verify("op", "op-pw-123", path=path) != "admin", (
        "forged accounts file accepted: op is now admin"
    )
