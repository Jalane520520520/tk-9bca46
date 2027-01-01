"""Run tools/dev_server.py's app for one verification run.

Usage: python serve.py EVIDENCE_DIR [--sql] [--print]

Beyond dev_server.py it:
- stops cleanly on SIGTERM as on Ctrl-C, deleting the app's data folder;
- writes EVIDENCE_DIR/state.json, which doctor.sh, cleanup.sh and issue_cert.py read;
- makes this run's test vendor key, EVIDENCE_DIR/test_vendor_key.pem, the only
  key the app trusts;
- with --sql, reads the local SQL Server that sql_up.py runs, as spm_reader;
- with --print, really prints when 打印 is clicked.
"""

import json
import os
import signal
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts/pytest_plugins"))
sys.path.insert(0, str(ROOT / "tools"))

import make_license  # noqa: E402
from dev_server import DevServer, serve_until_stopped  # noqa: E402
from nolic import gate_opened  # noqa: E402

from spm_report import license as app_license  # noqa: E402
from spm_report import web, web_state  # noqa: E402
from spm_report.sources.sql import SqlSource  # noqa: E402
from tests.live_app import PASSWORD  # noqa: E402

SQL_LOGINS = ROOT / "verify-evidence/sqlserver.env"


def sql_logins():
    return json.loads(SQL_LOGINS.read_text())


class VerifyServer(DevServer):
    is_sql_source = False

    def make_source(self, folder):
        if not self.is_sql_source:
            return super().make_source(folder)
        logins = sql_logins()
        settings = web_state.STATE["settings"]
        settings.source, settings.server, settings.auth = (
            "sql",
            logins["server"],
            "sql",
        )
        settings.user = logins["reader"]
        settings.password = logins["reader_password"]
        return SqlSource(settings)


def stop_like_ctrl_c(signum, frame):
    raise KeyboardInterrupt


def checked_out_commit():
    return subprocess.run(
        ["git", "-C", str(ROOT), "rev-parse", "HEAD"],
        capture_output=True,
        text=True,
    ).stdout.strip()


def main():
    evidence = Path(sys.argv[1]).resolve()
    options = sys.argv[2:]
    signal.signal(signal.SIGTERM, stop_like_ctrl_c)
    app_license.check = gate_opened(
        app_license.check, "verify-spm: licence check open"
    )
    key = evidence / "test_vendor_key.pem"
    key.unlink(missing_ok=True)
    app_license.PUBLIC_KEY_B64 = make_license.new_key(key)
    VerifyServer.is_sql_source = "--sql" in options
    app = VerifyServer()
    app.setUp()
    if "--print" in options:
        web.Handler.print_after = True
    source = (
        f"sql {sql_logins()['server']}:1433"
        if app.is_sql_source
        else "recorded export"
    )
    state = {
        "url": f"http://127.0.0.1:{app.port}",
        "port": app.port,
        "pid": os.getpid(),
        "data_dir": str(app.d),
        "repo": str(ROOT),
        "commit": checked_out_commit(),
        "password": PASSWORD,
        "machine": app_license.machine_code(),
        "test_vendor_key": str(key),
        "source": source,
    }
    (evidence / "state.json").write_text(json.dumps(state, indent=1))
    logged = {
        name: value for name, value in state.items() if name != "password"
    }
    sys.stdout.write(json.dumps(logged) + "\n")
    sys.stdout.flush()
    serve_until_stopped(app)
    sys.stdout.write("verify-spm: stopped, data folder removed\n")
    sys.stdout.flush()


if __name__ == "__main__":
    main()
