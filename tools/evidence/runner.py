"""One screenshot of the real app (scripts/evidence.sh copies this into tests/ of the
tree it photographs, runs it, and removes it again; it is never committed).

The app is the one the tests use (tests/live_app.LiveApp): the real web server over
the Client's recorded export, an Admin "admin" and an Operator "op" with PASSWORD,
the licence check off (scripts/run-suite.sh). Google Chrome is driven like a person.

The steps file (EVIDENCE_STEPS) defines `steps(shot)` and may define `App`, a LiveApp
subclass to start instead (for example one with two Databases). `shot` gives:
  shot.page     the Chrome page, 1180 x 720
  shot.url      the app's address, e.g. shot.page.goto(shot.url + "/admin")
  shot.app      the running LiveApp (its .d folder, .req(), .cookie ...)
  shot.log_in(who, password=PASSWORD)  through the login form
The page as `steps` leaves it is the screenshot (EVIDENCE_SHOT)."""

import importlib.util
import os
import types

from playwright.sync_api import sync_playwright

from tests.browser_support import browser_channel
from tests.live_app import PASSWORD, LiveApp


def _steps():
    spec = importlib.util.spec_from_file_location(
        "evidence_steps", os.environ["EVIDENCE_STEPS"]
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


STEPS = _steps()


class Evidence(getattr(STEPS, "App", LiveApp)):
    def test_evidence(self):
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(channel=browser_channel())
            context = browser.new_context(
                viewport={"width": 1180, "height": 720}, locale="zh-CN"
            )
            page = context.new_page()
            url = f"http://127.0.0.1:{self.port}"

            def log_in(who, password=PASSWORD):
                page.goto(url + "/")
                page.fill("input[name=user]", who)
                page.fill("input[name=password]", password)
                page.press("input[name=password]", "Enter")
                page.wait_for_load_state()

            STEPS.steps(
                types.SimpleNamespace(page=page, url=url, app=self, log_in=log_in)
            )
            page.screenshot(path=os.environ["EVIDENCE_SHOT"])
            browser.close()
