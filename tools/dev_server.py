import sys
import threading
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(
    0, str(Path(__file__).resolve().parents[1] / "scripts/pytest_plugins")
)

from nolic import gate_opened

from spm_report import license as lic
from tests.live_app import PASSWORD, LiveApp


class DevServer(LiveApp):
    def runTest(self):
        pass


def serve_until_stopped(app):
    try:
        threading.Event().wait()
    except KeyboardInterrupt:
        pass
    finally:
        app.doCleanups()


def main():
    lic.check = gate_opened(lic.check, "dev server: licence check open")
    app = DevServer()
    app.setUp()
    sys.stdout.write(
        f"http://127.0.0.1:{app.port}  admin / op, password {PASSWORD}\n"
    )
    sys.stdout.flush()
    serve_until_stopped(app)


if __name__ == "__main__":
    main()
