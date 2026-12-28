"""Run tools/dev_server.py's app for one verification run.

It differs from `python tools/dev_server.py` in three ways only:
- SIGTERM shuts the app down the same way Ctrl-C does, so its temporary data
  folder is deleted. A plain kill leaves that folder (with users.json) behind.
- It writes state.json in the run's evidence folder: url, pid, data folder,
  commit, machine code. doctor.sh and cleanup.sh read it.
- It makes a test vendor key for this run (test_vendor_key.pem in the evidence
  folder) and the app trusts only that key, as tests/test_reset_cert_page.py
  does. issue_cert.py signs reset certificates with it. The real vendor key
  is never read.

With --sql the app reads the local SQL Server that sql_up.py runs, through its
own SqlSource and the read-only spm_reader login, instead of the recorded copy.

With --print, 打印 really prints (the app's own setting; tests switch it off).
Only print_check.py uses it, on Windows, with a printer that writes to a file.

Usage: python serve.py EVIDENCE_DIR [--sql] [--print]   (launch.sh calls this; do not call it by hand)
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
sys.path.insert(0, str(ROOT / "tools"))

import make_license as ml  # noqa: E402
from nolic import gate_opened  # noqa: E402

from spm_report import license as lic  # noqa: E402
from spm_report import web, web_state  # noqa: E402
from spm_report.sources.sql import SqlSource  # noqa: E402
from tests.live_app import PASSWORD, LiveApp  # noqa: E402

SQL_LOGINS = ROOT / "verify-evidence/sqlserver.env"


class VerifyServer(LiveApp):
    use_sql = False

    def runTest(self):
        pass

    def make_source(self, folder):
        if not self.use_sql:
            return super().make_source(folder)
        who = json.loads(SQL_LOGINS.read_text())
        s = web_state.STATE["settings"]
        s.source, s.server, s.auth = "sql", who["server"], "sql"
        s.user, s.password = who["reader"], who["reader_password"]
        return SqlSource(s)


def stop(signum, frame):
    raise KeyboardInterrupt


def main():
    evidence = Path(sys.argv[1]).resolve()
    signal.signal(signal.SIGTERM, stop)
    lic.check = gate_opened(lic.check, "verify-spm: licence check open")
    key = evidence / "test_vendor_key.pem"
    key.unlink(missing_ok=True)
    lic.PUBLIC_KEY_B64 = ml.new_key(key)
    VerifyServer.use_sql = "--sql" in sys.argv[2:]
    app = VerifyServer()
    app.setUp()
    if "--print" in sys.argv[2:]:
        web.Handler.print_after = True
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
        "machine": lic.machine_code(),
        "test_vendor_key": str(key),
        "source": "sql 127.0.0.1:1433" if app.use_sql else "recorded export",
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
