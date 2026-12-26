"""The running app, for agent-browser: the real web server over the Client's recorded
Database export, with an Admin "admin" and an Operator "op" (password: PASSWORD in
tests/live_app.py) and the licence check open, as scripts/run-suite.sh opens it.

    python tools/dev_server.py

It prints the address on its first line, then serves until it is stopped. Every file
the app writes goes to a new temporary folder, removed when it stops.
"""

import sys
import threading
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from spm_report import license as lic
from tests.live_app import PASSWORD, LiveApp


def open_licence_gate():
    """The no-argument licence check passes; every other call goes to the real code."""
    real = lic.check

    def check(folder=None, *a, **k):
        if folder is None and not a and not k:
            return True, "dev server: licence check open"
        return real(folder, *a, **k)

    lic.check = check


class DevServer(LiveApp):
    def runTest(self):
        """unittest needs a test method to build the case; the server is the point."""


def main():
    open_licence_gate()
    app = DevServer()
    app.setUp()
    sys.stdout.write(
        f"http://127.0.0.1:{app.port}  admin / op, password {PASSWORD}\n"
    )
    sys.stdout.flush()
    try:
        threading.Event().wait()
    except KeyboardInterrupt:
        pass
    finally:
        app.doCleanups()


if __name__ == "__main__":
    main()
