"""Stop an agent run whose ticket names a file that is not in the repo (retro 12-22, finding 4).

Tickets 78 and 79 named red-team tests that lived only on a side branch. The implementer said
"That file is not in this repo" and wrote a weaker test of its own, which hid a real failure.
This runs before the agent starts and fails the run, so the label comes off and the ticket says why.

A `backticked` word counts as a repo path when it has a "/" and no spaces, does not start with
/ ~ . or a URL scheme, and either its first folder exists at the top of the repo or it ends in a
file extension. Each such path must exist in git at REV (default HEAD); a trailing "/" means a folder.

Usage: python3 scripts/check_ticket_paths.py TICKET_MD [REV]   (exit 0 = all found, 1 = missing)
"""

import re
import subprocess
import sys

TICKED = re.compile(r"`([^`\s]+)`")
EXTENSION = re.compile(r"\.[A-Za-z0-9]{1,6}$")


def git(*args):
    return subprocess.run(
        ["git", *args], capture_output=True, text=True, check=False
    )


def candidate_paths(text, top_level):
    """The backticked words that are meant as paths inside the repo, in order, once each."""
    seen = []
    for word in TICKED.findall(text):
        path = word.rstrip(".,:;")
        if (
            "/" not in path
            or path.startswith(("/", "~", ".", "http:", "https:"))
            or "://" in path
        ):
            continue
        if path.split("/", 1)[0] in top_level or EXTENSION.search(path):
            if path not in seen:
                seen.append(path)
    return seen


def missing_paths(text, rev="HEAD"):
    top = set(git("ls-tree", "--name-only", rev).stdout.split())
    return [
        p
        for p in candidate_paths(text, top)
        if git("cat-file", "-e", f"{rev}:{p.rstrip('/')}").returncode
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
    sys.stdout.write("Every path the ticket names is in the repo." + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
