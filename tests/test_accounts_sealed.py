import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from spm_report import auth


class Sealed(unittest.TestCase):
    def setUp(self):
        self.app = Path(tempfile.mkdtemp())
        self.state = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.app, True)
        self.addCleanup(shutil.rmtree, self.state, True)
        for p in (
            mock.patch.object(auth, "USERS_PATH", self.app / "users.json"),
            mock.patch.dict(os.environ, {"SPM_STATE_DIR": str(self.state)}),
        ):
            p.start()
            self.addCleanup(p.stop)
        auth.setup_admin("Admin-pw-1")
        auth.set_password("op", "Op-pw-123", role="operator")

    def test_file_has_no_readable_role(self):
        text = (self.app / "users.json").read_text("utf-8")
        self.assertNotIn("operator", text)
        self.assertNotIn("admin", text)

    def test_reinstall_keeps_accounts_and_no_new_admin(self):
        shutil.rmtree(self.app)
        self.app.mkdir()
        self.assertFalse(auth.needs_setup())
        self.assertEqual(auth.verify("admin", "Admin-pw-1"), "admin")
        self.assertFalse(auth.setup_admin("Hacker-pw-1"))

    def test_notepad_plaintext_is_ignored(self):
        plain = json.loads(json.dumps(auth.load()))
        plain["users"]["op"]["role"] = "admin"
        (self.app / "users.json").write_text(json.dumps(plain), "utf-8")
        self.assertEqual(auth.verify("op", "Op-pw-123"), "operator")

    def test_garbage_file_falls_back(self):
        (self.app / "users.json").write_text("xx", "utf-8")
        self.assertEqual(auth.verify("admin", "Admin-pw-1"), "admin")

    def test_old_plaintext_migrates_once(self):
        for copy in auth._mirrors(auth.USERS_PATH):
            copy.unlink()
        (self.app / ".installed").unlink()
        old = {"users": {"a": {"role": "admin", "salt": "00", "hash": "x"}}}
        (self.app / "users.json").write_text(json.dumps(old), "utf-8")
        self.assertIn("a", auth.load()["users"])
