"""Stop an agent run whose ticket names a red-team file that is not in the repo (retro 12-22, finding 4).

Tickets 78 and 79 named red-team tests that lived only on a side branch. The implementer said
"That file is not in this repo" and wrote a weaker test of its own, which hid a real failure.
This runs before the agent starts and fails the run, so the label comes off and the ticket says why.

Only `backticked` paths under redteam-results/ are checked: those are files the agent must copy,
never write. Other paths in a ticket may be files the ticket asks the agent to create, so their
absence says nothing. A trailing ":120" or "::TestName" is a place inside the file and is dropped.
Each path must exist in git at REV (default HEAD); a trailing "/" means a folder.

Usage: python3 scripts/check_ticket_paths.py TICKET_MD [REV]   (exit 0 = all found, 1 = missing)
"""

import re
import subprocess
import sys
from pathlib import Path

BACKTICKED = re.compile(r"`([^`\s]+)`")
RED_TEAM_FOLDER = "redteam-results/"
REPO = Path(__file__).resolve().parents[1]


def candidate_paths(text):
    """The red-team paths the ticket names, in order, once each."""
    seen = []
    for word in BACKTICKED.findall(text):
        path = word.split(":", 1)[0].rstrip(".,;")
        if path.startswith(RED_TEAM_FOLDER) and path not in seen:
            seen.append(path)
    return seen


def missing_paths(text, rev="HEAD"):
    return [
        path
        for path in candidate_paths(text)
        if subprocess.run(
            [
                "git",
                "-C",
                str(REPO),
                "cat-file",
                "-e",
                f"{rev}:{path.rstrip('/')}",
            ],
            capture_output=True,
            check=False,
        ).returncode
    ]


def main(argv):
    rev = argv[2] if len(argv) > 2 else "HEAD"
    with open(argv[1], encoding="utf-8") as f:
        missing = missing_paths(f.read(), rev)
    for path in missing:
        sys.stdout.write(
            f"::error::The ticket names `{path}`, which is not in the repo at {rev}."
            + "\n"
        )
    if missing:
        sys.stdout.write(
            "Put the file on the base branch, or fix the path in the ticket, then re-add the label."
            + "\n"
        )
        return 1
    sys.stdout.write(
        "Every red-team path the ticket names is in the repo." + "\n"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
