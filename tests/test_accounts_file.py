"""The accounts file refuses edits made outside the app (ticket 75)."""

import hashlib
import hmac
import json
import os
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from spm_report import accounts_file, auth, secret


class EditedOutsideTheApp(unittest.TestCase):
    def setUp(self):
        self.folder = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.folder, True)
        self.path = self.folder / "users.json"
        auth.set_password("admin", "Admin-pw-1", role="admin", path=self.path)
        auth.set_password("op", "Op-pw-123", role="operator", path=self.path)

    def _inner(self) -> dict:
        outer = json.loads(self.path.read_text("utf-8"))
        return json.loads(secret.unprotect(outer["sealed"], self.folder))

    def _write(self, outer: dict) -> None:
        self.path.write_text(json.dumps(outer), "utf-8")

    def test_file_the_app_wrote_is_read(self):
        self.assertEqual(auth.verify("admin", "Admin-pw-1", self.path), "admin")
        self.assertEqual(auth.verify("op", "Op-pw-123", self.path), "operator")

    def test_resealed_file_with_its_old_check_is_refused(self):
        outer = json.loads(self.path.read_text("utf-8"))
        data = self._inner()
        data["users"]["op"]["role"] = "admin"
        data["users"]["admin"]["role"] = "operator"
        outer["sealed"] = secret.protect(json.dumps(data), self.folder)
        self._write(outer)
        self.assertIsNone(auth.verify("op", "Op-pw-123", self.path))

    def test_resealed_file_without_the_key_file_is_refused_once_checked(self):
        data = self._inner()
        data["users"]["op"]["role"] = "admin"
        data["users"]["admin"]["role"] = "operator"
        self._write(
            {
                "sealed": secret.protect(json.dumps(data), self.folder),
                "check": "0" * 64,
            }
        )
        (self.folder / accounts_file.KEY_NAME).unlink()
        self.assertIsNone(auth.verify("op", "Op-pw-123", self.path))

    def test_second_admin_is_refused_even_with_a_valid_check(self):
        data = self._inner()
        data["users"]["op"]["role"] = "admin"
        # someone who also takes the key and redoes the check, as the app would
        key = bytes.fromhex(
            secret.unprotect(
                (self.folder / accounts_file.KEY_NAME).read_text("utf-8"),
                self.folder,
            )
        )
        sealed = secret.protect(json.dumps(data), self.folder)
        check = hmac.new(key, sealed.encode(), hashlib.sha256).hexdigest()
        self._write({"sealed": sealed, "check": check})
        self.assertIsNone(auth.verify("op", "Op-pw-123", self.path))
        self.assertIsNone(auth.verify("admin", "Admin-pw-1", self.path))

    def test_file_from_before_the_check_is_read_and_checked_at_next_save(self):
        data = self._inner()
        (self.folder / accounts_file.KEY_NAME).unlink()
        self._write({"sealed": secret.protect(json.dumps(data), self.folder)})
        self.assertEqual(auth.verify("op", "Op-pw-123", self.path), "operator")
        auth.save(auth.load(self.path), self.path)
        self.assertIn("check", json.loads(self.path.read_text("utf-8")))
        self.assertTrue((self.folder / accounts_file.KEY_NAME).exists())

    def test_old_plain_file_with_two_admins_is_refused(self):
        data = self._inner()
        data["users"]["op"]["role"] = "admin"
        self._write(data)
        self.assertIsNone(auth.verify("op", "Op-pw-123", self.path))


class OneAdmin(unittest.TestCase):
    def test_a_second_admin_cannot_be_saved(self):
        folder = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, folder, True)
        two = {"users": {"a": {"role": "admin"}, "b": {"role": "admin"}}}
        with self.assertRaises(accounts_file.NotAccounts):
            accounts_file.sealed_text(two, folder)


class EditedCopyFallsBackToAnother(unittest.TestCase):
    def setUp(self):
        self.app = Path(tempfile.mkdtemp())
        self.state = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.app, True)
        self.addCleanup(shutil.rmtree, self.state, True)
        for p in (
            mock.patch.object(auth, "USERS_PATH", self.app / "users.json"),
            mock.patch.dict(
                os.environ, {"SPM_STATE_DIR": str(self.state)}, clear=False
            ),
        ):
            p.start()
            self.addCleanup(p.stop)
        for k in ("ProgramData", "LOCALAPPDATA"):
            os.environ.pop(k, None)
        auth.setup_admin("Admin-pw-1")
        auth.set_password("op", "Op-pw-123", role="operator")

    def test_edited_program_folder_copy_gives_way_to_the_state_copy(self):
        path = self.app / "users.json"
        outer = json.loads(path.read_text("utf-8"))
        data = json.loads(secret.unprotect(outer["sealed"], self.app))
        data["users"]["op"]["role"] = "admin"
        path.write_text(
            json.dumps({"sealed": secret.protect(json.dumps(data), self.app)}),
            "utf-8",
        )
        self.assertEqual(auth.verify("op", "Op-pw-123"), "operator")
        self.assertEqual(auth.verify("admin", "Admin-pw-1"), "admin")


if __name__ == "__main__":
    unittest.main()
