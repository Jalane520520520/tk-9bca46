"""TEST-ONLY plugin (load with -p nolic). Not part of the app.

Opens one gate for the whole suite: the no-argument call license.check(), which
the web server makes at start-up (the install check). Every call WITH arguments
goes to the real licence code, so the licence tests still test the real check.
The app code is not changed. tools/dev_server.py opens the same gate with
`gate_opened`, so the suite and the dev server cannot drift apart.
"""

import pytest


def gate_opened(real, message="test gate open"):
    """`real` (license.check) with its no-argument call passing with `message`;
    every other call goes to `real`. The server prints `message` at start-up."""

    def check(folder=None, *a, **k):
        if folder is None and not a and not k:
            return True, message
        return real(folder, *a, **k)

    return check


@pytest.fixture(autouse=True)
def _license_gate_open(monkeypatch):
    from spm_report import license as lic

    monkeypatch.setattr(lic, "check", gate_opened(lic.check))
