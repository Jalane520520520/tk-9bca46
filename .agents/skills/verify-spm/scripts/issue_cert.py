"""Sign a 重设管理员.lic for one verification run, with that run's test key.

Usage: python issue_cert.py RUN [--expired] [--other-pc] [--not-reset] [--name NAME]

Writes verify-evidence/RUN/<NAME or 重设管理员.lic> and prints its path.
- default: a valid reset certificate for this PC, expiring in 30 days;
- --expired: it expired 30 days ago (the app says 该重设证书已过期…);
- --other-pc: it names another machine code (…与本机不匹配…);
- --not-reset: a licence, not a reset certificate (…不是重设证书…).
"""

import argparse
import datetime
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))

import make_license  # noqa: E402

from spm_report import clock  # noqa: E402


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("run")
    parser.add_argument("--expired", action="store_true")
    parser.add_argument("--other-pc", action="store_true")
    parser.add_argument("--not-reset", action="store_true")
    parser.add_argument("--name", default="重设管理员.lic")
    arguments = parser.parse_args()
    evidence = ROOT / "verify-evidence" / arguments.run
    state = json.loads((evidence / "state.json").read_text())
    key = Path(state["test_vendor_key"])
    if key.parent != evidence:
        raise SystemExit(f"refusing a key outside {evidence}: {key}")
    days = -30 if arguments.expired else 30
    expires = (clock.today() + datetime.timedelta(days=days)).isoformat()
    machine = "0000-0000-0000-0000" if arguments.other_pc else state["machine"]
    cert = make_license.issue(
        make_license.load_key(key),
        "verify-spm",
        machine,
        expires=expires,
        reset_admin=not arguments.not_reset,
    )
    out = evidence / arguments.name
    out.write_text(json.dumps(cert, ensure_ascii=False), "utf-8")
    sys.stdout.write(f"{out}\n")


if __name__ == "__main__":
    main()
