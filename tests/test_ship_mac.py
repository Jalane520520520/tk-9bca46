"""A failed ship must leave no process behind on the Mac (the Mac half of tests/test_ship_to_server.py).

tools/ship_mac.py is a Mac-only tool, so Windows leaves this file out (the one mark below). It runs on the Mac (push hook,
scripts/run-suite.sh) and in the Linux job of .github/workflows/checks.yml.
Nothing here reaches the relay, Aliyun or the factory server: every outside call is replaced, and the two
tunnel processes are harmless `sleep` children.
"""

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
    """A warm build folder with nothing to build, and stand-ins for every outside command."""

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
                    check=False,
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
