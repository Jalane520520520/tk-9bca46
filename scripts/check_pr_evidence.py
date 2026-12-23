"""Fail a pull request whose description has no real evidence (retro 12-22, finding 2).

Jalane flagged weak PR evidence four times on 12-21/22; until now the rule lived only in prompts
and memory. A description passes when it has either:
  - a before AND an after picture of the real app: two or more images uploaded to GitHub
    (https://github.com/user-attachments/...), which also show in the phone app; or
  - a line starting "No screen:" that says why nothing is visible, plus the real command and its
    raw output in a fenced block (```).

Usage: python3 scripts/check_pr_evidence.py BODY_FILE   (exit 0 = pass, 1 = fail)
"""

import re
import sys

UPLOAD = r"https://github\.com/user-attachments/"
# Group 1 or 2 is the picture's address, so a picture is counted once whatever its alt text.
IMAGE = re.compile(
    rf"!\[[^\]]*\]\(({UPLOAD}[^)\s]+)\)"
    rf"|<img\b[^>]*\bsrc=[\"']({UPLOAD}[^\"']+)[\"']",
)
NO_SCREEN = re.compile(r"^\W*no screen:\s*\S", re.IGNORECASE | re.MULTILINE)
FENCE = re.compile(r"^```[^\n]*\n.*?\n```", re.MULTILINE | re.DOTALL)
HTML_COMMENT = re.compile(r"<!--.*?-->", re.DOTALL)


def problems(body):
    """What the description lacks; empty when it passes."""
    # A template's hidden hint is not evidence, and one picture pasted twice, even as "before"
    # and "after", is not a before and an after.
    shown = HTML_COMMENT.sub("", body)
    found = len({markdown or html for markdown, html in IMAGE.findall(shown)})
    if found >= 2:
        return []
    # The reason is prose: a "No screen:" line inside the output block is not a reason.
    if NO_SCREEN.search(FENCE.sub("", shown)) and FENCE.search(shown):
        return []
    return [
        f"Evidence: {found} picture(s) uploaded to GitHub; a change on screen needs a before AND an after "
        "(drag them into the description, or use scripts/evidence.sh).",
        'A change with nothing on screen needs a "No screen: <why>" line plus the real command and its '
        "output in a ``` block.",
    ]


def main(argv):
    with open(argv[1], encoding="utf-8") as f:
        missing = problems(f.read())
    for line in missing:
        sys.stdout.write(f"::error::{line}" + "\n")
    if not missing:
        sys.stdout.write("Evidence present." + "\n")
    return 1 if missing else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
