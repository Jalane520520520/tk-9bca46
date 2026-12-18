"""TEST-ONLY plugin (load with -p requireui). Not part of the app.

A test that needs a screen (tkinter, Playwright) skips itself when the library is
missing. On a developer machine that is fine; on CI a silent skip hides a test that
never ran. Set REQUIRE_UI to the names that must be present, comma separated:

    REQUIRE_UI=tkinter            a skip whose reason mentions tkinter becomes a failure
    REQUIRE_UI=tkinter,playwright both
    REQUIRE_UI=1                  all known screen libraries

Unset or empty: skips stay skips.
"""

import os

import pytest

KNOWN = ("tkinter", "playwright")


def _wanted():
    raw = os.environ.get("REQUIRE_UI", "").strip().lower()
    if raw in ("", "0"):
        return ()
    return KNOWN if raw == "1" else tuple(x.strip() for x in raw.split(","))


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item, call):
    outcome = yield
    rep = outcome.get_result()
    if not rep.skipped:
        return
    reason = str(
        rep.longrepr[2] if isinstance(rep.longrepr, tuple) else rep.longrepr
    )
    for name in _wanted():
        if name in reason.lower():
            rep.outcome = "failed"
            rep.longrepr = (
                f"REQUIRE_UI={name}: skipped, but it must run here ({reason})"
            )
            return
