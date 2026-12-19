"""A failed install must leave the old app complete and running (the factory server's half).

Nothing here reaches the relay, Aliyun or the factory server: every outside call is replaced.
The Mac half (no process left behind) has its own file.
"""

import json
import os
import shutil
import sys
import zipfile
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import ship_to_server as ship

EXE = ship.NAME + ".exe"
OLD_DLL, NEW_DLL, SQL = (
    "_internal/old.dll",
    "_internal/added/new.dll",
    "queries.sql",
)
SEND = [EXE, OLD_DLL, NEW_DLL, SQL]


# ---- factory server: swap ----


class Server:
    """The app folder before the swap, the received zip, and an app that can be closed and started."""

    def __init__(self, tmp_path, monkeypatch):
        self.swap_dir, self.app = tmp_path / "t_swap", tmp_path / "app"
        self.swap_dir.mkdir()
        for k in (EXE, OLD_DLL, SQL):
            (self.app / k).parent.mkdir(parents=True, exist_ok=True)
            (self.app / k).write_text("old " + k)
        (self.app / "settings.ini").write_text("the customer's settings")
        self.before = self.files()
        with zipfile.ZipFile(self.swap_dir / "new.zip", "w") as z:
            for k in SEND:
                (tmp_path / "one").write_text("new " + k)
                z.write(tmp_path / "one", k)
            manifest = {
                k: ship.hashlib.sha256(("new " + k).encode()).hexdigest()
                for k in SEND
            }
            z.writestr(
                "job.json",
                json.dumps(
                    {
                        "target": str(self.app),
                        "backup": str(tmp_path / "backup"),
                        "manifest": manifest,
                        "send": SEND,
                    }
                ),
            )
        self.is_running = True
        monkeypatch.setattr(ship, "SWAP", f"{self.swap_dir}{os.sep}")
        monkeypatch.setattr(ship, "INSTALLED", str(self.app))
        monkeypatch.setattr(
            ship, "processes", lambda exe: [41] if self.is_running else []
        )
        monkeypatch.setattr(
            ship,
            "port_answers",
            lambda folder, since: 200 if self.is_running else None,
        )
        monkeypatch.setattr(
            ship,
            "subprocess",
            SimpleNamespace(run=self.close, Popen=self.start),
        )

    def close(self, command, **_):
        assert command[0] == "taskkill"
        self.is_running = False

    def start(self, command, **_):
        assert command == [str(self.app / EXE)]
        self.is_running = True

    def files(self):
        return {
            p.relative_to(self.app).as_posix(): p.read_text()
            for p in self.app.rglob("*")
            if p.is_file()
        }

    def swap(self):
        ship.swap_task()
        return (self.swap_dir / "ship.log").read_text("utf-8")


@pytest.fixture
def server(tmp_path, monkeypatch):
    return Server(tmp_path, monkeypatch)


def fail_copy_of(monkeypatch, server, name, half_written):
    real = shutil.copyfile

    def copyfile(src, dst, **options):
        if Path(dst) == server.app / name and "backup" not in Path(src).parts:
            if half_written:
                Path(dst).write_text("half")
            raise PermissionError(13, "in use", str(dst))
        return real(src, dst, **options)

    monkeypatch.setattr(shutil, "copyfile", copyfile)


def test_swap_replaces_the_files_and_starts_the_app(server):
    log = server.swap()
    assert "RESULT ok" in log
    assert server.files() == {
        **{k: "new " + k for k in SEND},
        "settings.ini": "the customer's settings",
    }
    assert server.is_running


def test_an_app_that_misses_the_first_close_request_is_asked_again(
    server, monkeypatch
):
    clock, asked = [0.0], []

    def close(command, **_):
        asked.append(command)
        server.is_running = len(asked) < 2

    monkeypatch.setattr(
        ship, "subprocess", SimpleNamespace(run=close, Popen=server.start)
    )
    monkeypatch.setattr(
        ship,
        "time",
        SimpleNamespace(
            time=lambda: clock[0],
            sleep=lambda s: clock.__setitem__(0, clock[0] + s),
        ),
    )
    assert ship.close_app(EXE)
    assert len(asked) == 2


@pytest.mark.parametrize(
    "half_written", [False, True], ids=["nothing_written", "half_written"]
)
@pytest.mark.parametrize("name", SEND, ids=["exe", "old_dll", "new_dll", "sql"])
def test_failed_copy_puts_the_old_app_back_and_starts_it(
    server, monkeypatch, name, half_written
):
    fail_copy_of(monkeypatch, server, name, half_written)
    log = server.swap()
    assert "RESULT failed" in log
    assert server.files() == server.before
    assert server.is_running, log


def test_files_that_cannot_be_put_back_are_named_and_do_not_stop_the_rest(
    server, monkeypatch
):
    fail_copy_of(monkeypatch, server, SQL, half_written=True)
    real_copy2, real_remove = shutil.copy2, os.remove

    def copy2(src, dst, **options):
        if Path(dst) == server.app / OLD_DLL:
            raise PermissionError(13, "in use", str(dst))
        return real_copy2(src, dst, **options)

    def remove(p, **options):
        if Path(p) == server.app / NEW_DLL:
            raise PermissionError(13, "in use", str(p))
        return real_remove(p, **options)

    monkeypatch.setattr(shutil, "copy2", copy2)
    monkeypatch.setattr(os, "remove", remove)
    log = server.swap()
    assert server.files() == {
        **server.before,
        OLD_DLL: "new " + OLD_DLL,
        NEW_DLL: "new " + NEW_DLL,
    }
    assert server.is_running, log
    named = next(line for line in log.splitlines() if "NOT PUT BACK" in line)
    assert (
        OLD_DLL in named
        and NEW_DLL in named
        and SQL not in named
        and EXE not in named
    )
    assert "RESULT failed" in log
