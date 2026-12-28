import re
import subprocess
import sys
from pathlib import Path

BACKTICKED = re.compile(r"`([^`\s]+)`")
RED_TEAM_FOLDER = "redteam-results/"
REPO = Path(__file__).resolve().parents[1]


def candidate_paths(text):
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
