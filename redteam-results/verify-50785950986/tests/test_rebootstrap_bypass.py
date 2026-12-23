import os
import shutil

from spm_report import auth, secret


def _install(tmp_path, monkeypatch):
    monkeypatch.setattr(auth, "USERS_PATH", tmp_path / "users.json")
    monkeypatch.setenv("SPM_STATE_DIR", str(tmp_path / "state"))
    monkeypatch.setenv("ProgramData", str(tmp_path / "pd"))
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "la"))
    auth.set_password("admin", "real-pass-1", role="admin")  # also writes mirrors
    auth.setup_admin  # noqa


def test_deleting_only_users_json_does_not_reopen_setup(tmp_path, monkeypatch):
    _install(tmp_path, monkeypatch)
    (tmp_path / "users.json").unlink()
    assert auth.needs_setup() is False


def test_deleting_users_json_mark_and_mirrors_reopens_setup(tmp_path, monkeypatch):
    """Needs write access to the install dir AND the mirror dirs (ProgramData\\SPMReport etc)."""
    _install(tmp_path, monkeypatch)
    auth.write_atomic(auth._mark(None), "1")  # what setup_admin leaves behind
    (tmp_path / "users.json").unlink()
    auth._mark(None).unlink()
    for m in auth._mirrors(auth.USERS_PATH):
        m.unlink()
    assert auth.needs_setup() is False, "all state removed: first-time setup is open again, new admin can be set"
