import ast
import json
import os
import signal
import subprocess
import sys
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import ship_mac
import ship_to_server as ship

pytestmark = pytest.mark.skipif(
    sys.platform == "win32", reason="tools/ship_mac.py is a Mac-only tool"
)

EXE = ship.NAME + ".exe"
SQL = "queries.sql"


class Mac:
    def __init__(self, tmp_path, monkeypatch):
        app, out = tmp_path / "app", tmp_path / "out"
        dist = app / "dist" / ship.NAME
        for p, text in {
            app / "spm_report/license.py": f"KEY = '{ship_mac.RELEASE_PUB}'",
            app / "run_web.py": "",
            app / "spm.ico": "",
            dist / EXE: "exe",
            dist / SQL: "sql",
            out / "relay_hosts": "known",
        }.items():
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(text)
        for name, value in {"APP": app, "DIST": dist, "OUT": out}.items():
            monkeypatch.setattr(ship_mac, name, value)
        (out / "built_from.sig").write_text(ship_mac.source_hash())
        self.address, self.relay_works = "192.0.2.7\n", True
        self.web, self.ssh = ["sleep", "60"], ["sleep", "60"]
        self.children = []
        monkeypatch.setattr(
            ship_mac,
            "subprocess",
            SimpleNamespace(
                run=self.run, Popen=self.popen, DEVNULL=subprocess.DEVNULL
            ),
        )

    def run(self, command, **_):
        answer = {
            "rsync": "",
            "ssh-keygen": ship_mac.RELAY_KEY,
            "ipconfig": self.address,
        }
        if command[0] == "aliyun":
            result = {
                "InvocationStatus": "Success",
                "Output": "MARK start 1.0\nRESULT ok\nMARK server part 2.0\n",
            }
            body = {
                "InvokeId": "t-1",
                "Invocation": {
                    "InvocationResults": {"InvocationResult": [result]}
                },
            }
            return SimpleNamespace(
                returncode=0 if self.relay_works else 1,
                stdout=json.dumps(body),
                stderr="relay is down",
            )
        return SimpleNamespace(
            returncode=0, stdout=answer[command[0]], stderr=""
        )

    def popen(self, command, **_):
        stand_in = self.web if "http.server" in command else self.ssh
        child = subprocess.Popen(stand_in, start_new_session=True)
        self.children.append(child)
        if stand_in == ["true"]:
            while (
                "Z"
                not in subprocess.run(
                    ["ps", "-o", "stat=", "-p", str(child.pid)],
                    capture_output=True,
                    text=True,
                ).stdout
            ):
                time.sleep(0.01)
        return child

    def ship(self):
        ship_mac.ship(
            SimpleNamespace(
                install=False, backup=None, full=False, source=Path("unused")
            )
        )

    def left_running(self):
        left = []
        for child in self.children:
            try:
                child.wait(timeout=1)
            except subprocess.TimeoutExpired:
                left.append(child.args)
        return left


@pytest.fixture
def mac(tmp_path, monkeypatch):
    m = Mac(tmp_path, monkeypatch)
    yield m
    for child in m.children:
        if child.poll() is None:
            os.killpg(child.pid, signal.SIGKILL)
            child.wait()


def test_ship_leaves_no_process_after_a_good_run(mac):
    mac.ship()
    assert len(mac.children) == 2
    assert mac.left_running() == []


def test_web_server_is_stopped_when_ssh_cannot_start(mac):
    mac.ssh = ["/nonexistent/ssh"]
    with pytest.raises(FileNotFoundError):
        mac.ship()
    assert len(mac.children) == 1
    assert mac.left_running() == []


def test_no_process_is_left_when_the_relay_fails(mac):
    mac.relay_works = False
    with pytest.raises(ship.Stop, match="relay is down"):
        mac.ship()
    assert len(mac.children) == 2
    assert mac.left_running() == []


def test_ssh_is_stopped_when_the_web_server_already_died(mac):
    mac.web, mac.relay_works = ["true"], False
    with pytest.raises(ship.Stop, match="relay is down"):
        mac.ship()
    assert mac.left_running() == []


def test_no_en0_address_stops_before_anything_starts(mac):
    mac.address = ""
    with pytest.raises(ship.Stop, match="en0 has no address"):
        mac.ship()
    assert mac.children == []


def test_a_stop_run_as_a_script_prints_stop_and_exits_non_zero(tmp_path):
    bin_dir, home = tmp_path / "bin", tmp_path / "home"
    bin_dir.mkdir()
    (bin_dir / "rsync").write_text("#!/bin/sh\n")
    (bin_dir / "rsync").chmod(0o755)
    license_file = home / ".local/spm-build/fast/app/spm_report/license.py"
    license_file.parent.mkdir(parents=True)
    license_file.write_text("KEY = 'not the release key'")
    run = subprocess.run(
        [sys.executable, ship_mac.__file__, "--source", str(tmp_path)],
        env=dict(
            os.environ,
            HOME=str(home),
            PATH=f"{bin_dir}{os.pathsep}{os.environ['PATH']}",
        ),
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert run.returncode != 0
    assert run.stderr.strip() == (
        "STOP: the release public key is not in license.py"
    )


def test_the_server_script_does_not_import_the_mac_tool():
    tree = ast.parse(Path(ship.__file__).read_text("utf-8"))
    imported = {
        name
        for node in ast.walk(tree)
        for name in (
            [a.name for a in node.names]
            if isinstance(node, ast.Import)
            else [node.module]
            if isinstance(node, ast.ImportFrom)
            else []
        )
    }
    assert "ship_mac" not in imported
