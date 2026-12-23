"""Fail a pull request whose description shows no evidence (retro 12-22, finding 2).

Passes on a picture, or on a ``` block with the command and its output.
Usage: python3 scripts/check_pr_evidence.py BODY_FILE   (exit 0 = pass, 1 = fail)
"""

import re
import sys

EVIDENCE = re.compile(
    r"!\[[^\]]*\]\([^)\s]+\)|<img\b|^```[^\n]*\n.*?\n```",
    re.MULTILINE | re.DOTALL,
)
HTML_COMMENT = re.compile(r"<!--.*?-->", re.DOTALL)


def passes(body):
    return bool(EVIDENCE.search(HTML_COMMENT.sub("", body)))


def main(argv):
    with open(argv[1], encoding="utf-8") as f:
        if passes(f.read()):
            return 0
    sys.stdout.write(
        "::error::No evidence: add a picture, or a ``` block with the command and its output.\n"
    )
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
