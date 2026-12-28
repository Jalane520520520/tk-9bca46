"""Run tools/dev_server.py's app for one verification run.

It differs from `python tools/dev_server.py` in two ways only:
- SIGTERM shuts the app down the same way Ctrl-C does, so its temporary data
  folder is deleted. A plain kill leaves that folder (with users.json) behind.
- It writes state.json in the run's evidence folder: url, pid, data folder,
  commit. doctor.sh and cleanup.sh read it.

Usage: python serve.py EVIDENCE_DIR   (launch.sh calls this; do not call it by hand)
"""

import json
import os
import signal
import subprocess
import sys
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts/pytest_plugins"))

from nolic import gate_opened  # noqa: E402

from spm_report import license as lic  # noqa: E402
from tests.live_app import PASSWORD, LiveApp  # noqa: E402


class VerifyServer(LiveApp):
    def runTest(self):
        pass


def stop(signum, frame):
    raise KeyboardInterrupt


def main():
    evidence = Path(sys.argv[1]).resolve()
    signal.signal(signal.SIGTERM, stop)
    lic.check = gate_opened(lic.check, "verify-spm: licence check open")
    app = VerifyServer()
    app.setUp()
    commit = subprocess.run(
        ["git", "-C", str(ROOT), "rev-parse", "HEAD"],
        capture_output=True,
        text=True,
    ).stdout.strip()
    state = {
        "url": f"http://127.0.0.1:{app.port}",
        "port": app.port,
        "pid": os.getpid(),
        "data_dir": str(app.d),
        "repo": str(ROOT),
        "commit": commit,
        "password": PASSWORD,
    }
    (evidence / "state.json").write_text(json.dumps(state, indent=1))
    sys.stdout.write(json.dumps(state) + "\n")
    sys.stdout.flush()
    try:
        threading.Event().wait()
    except KeyboardInterrupt:
        pass
    finally:
        app.doCleanups()
        sys.stdout.write("verify-spm: stopped, data folder removed\n")
        sys.stdout.flush()


if __name__ == "__main__":
    main()
