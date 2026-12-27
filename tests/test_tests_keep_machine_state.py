import datetime
import os
import sys
import tempfile
from pathlib import Path

import pytest

from spm_report import auth
from spm_report import license as lic
from tests.access_support import A

TEMP = Path(os.path.realpath(tempfile.gettempdir()))
TWICE = pytest.mark.parametrize("run", ["first", "second"])


@TWICE
def test_the_licence_date_copy_in_the_registry_is_the_tests_own(
    run, monkeypatch, tmp_path
):
    monkeypatch.setattr(sys, "platform", "win32")
    assert lic._reg_read() is None
    lic.write_last_seen(tmp_path, A, datetime.date.fromisoformat("2026-03-04"))
    assert lic._reg_read() is not None


@TWICE
def test_the_account_copies_outside_the_app_folder_are_the_tests_own(
    run, monkeypatch, tmp_path
):
    monkeypatch.setattr(auth, "USERS_PATH", tmp_path / "users.json")
    monkeypatch.delenv("SPM_STATE_DIR", raising=False)
    copies = auth._mirrors(auth.USERS_PATH)
    assert copies
    assert not any(c.exists() for c in copies)
    auth.save({"users": {"a": {"role": "admin", "salt": "00", "hash": "x"}}})
    assert all(c.exists() for c in copies)
    assert all(Path(os.path.realpath(c)).is_relative_to(TEMP) for c in copies)


@TWICE
def test_the_users_home_documents_and_desktop_launcher_folders_are_the_tests_own(
    run, monkeypatch
):
    from spm_report import config, web

    monkeypatch.setattr(sys, "platform", "win32")
    named = [
        Path.home(),
        config.documents_dir(),
        config.default_output_dir(),
        *web.launcher_dirs(),
    ]
    assert len(named) == 4
    assert all(Path(os.path.realpath(p)).is_relative_to(TEMP) for p in named)


@TWICE
def test_the_own_home_has_the_app_data_folders_windows_looks_for_under_it(
    run,
):
    home = Path(os.environ["USERPROFILE"])
    assert (home / "AppData" / "Local").is_dir()
    assert (home / "AppData" / "Roaming").is_dir()


@pytest.mark.skipif(sys.platform != "win32", reason="asks the Windows shell")
def test_the_windows_shell_finds_local_app_data_with_the_tests_own_home():
    import subprocess

    CSIDL_LOCAL_APPDATA = 0x1C
    code = (
        "import ctypes; b = ctypes.create_unicode_buffer(260);"
        f"hr = ctypes.windll.shell32.SHGetFolderPathW(0, {CSIDL_LOCAL_APPDATA}, 0, 0, b);"
        "print(hr & 0xFFFFFFFF, b.value)"
    )
    out = subprocess.run(
        [sys.executable, "-c", code], capture_output=True, text=True, check=True
    ).stdout.split(None, 1)
    assert out[0] == "0", out
    assert Path(os.path.realpath(out[1].strip())).is_relative_to(TEMP), out
