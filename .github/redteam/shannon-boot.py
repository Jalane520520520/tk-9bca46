"""Start the real SPM web app headless for Shannon to attack (ticket 60).

Runs on the GitHub runner, NOT shipped. Seeds an admin and an operator, starts the app's own
`web.serve` on 127.0.0.1:8765 with the mock data source (no factory, no real Database), checks a
login works, then stays up for the whole scan. A separate socat exposes it on 0.0.0.0 so Shannon's
worker container can reach it. Password comes from SPM_BOOT_PW (set per run, never committed).
"""
from __future__ import annotations

import http.client
import os
import sys
import threading
import time
import urllib.parse

from spm_report import auth, license as lic, web, web_state

PW = os.environ["SPM_BOOT_PW"]
PORT = 8765

# CI-only: the licence is a per-machine signed certificate this throwaway runner cannot have,
# so web.serve would refuse to start. Bypass the gate for the test target only. This changes
# nothing shipped; Shannon still reads license.py as source and reports its flaws by code analysis.
lic.check = lambda *a, **k: (True, "red-team CI run: licence check bypassed")

for name, role in (("admin", "admin"), ("op", "operator")):
    auth.set_password(name, PW, role=role)

httpd = web.serve("mock", port=PORT, open_browser=False)
web_state.STATE["settings"].output_dir = os.path.abspath("boot-out")
os.makedirs(web_state.STATE["settings"].output_dir, exist_ok=True)
threading.Thread(target=httpd.serve_forever, daemon=True).start()

# Self-check: a wrong password is refused and the right one is accepted, so a broken seed
# fails here with a clear message instead of deep inside the scan.
def login(user, password):
    c = http.client.HTTPConnection("127.0.0.1", PORT, timeout=30)
    c.request(
        "POST", "/login",
        urllib.parse.urlencode({"user": user, "password": password}),
        {"Content-Type": "application/x-www-form-urlencoded"},
    )
    r = c.getresponse()
    r.read()
    return r.status, (r.getheader("Set-Cookie") or "")

time.sleep(1)
bad = login("admin", PW + "x")
good = login("admin", PW)
if "Set-Cookie" not in ("Set-Cookie" if good[1] else "") and not good[1]:
    print(f"BOOT FAIL: admin login gave no cookie (status {good[0]})", flush=True)
    sys.exit(1)
if bad[1]:
    print("BOOT FAIL: a wrong password was accepted", flush=True)
    sys.exit(1)
print(f"BOOT READY: app on 127.0.0.1:{PORT}, admin+op seeded, login verified", flush=True)

while True:
    time.sleep(3600)
