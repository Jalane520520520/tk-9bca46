"""Every requirement marked done in 需求.json has a check recorded in its `checks`.

Usage:
python check_requirements_trace.py 需求.json --baseline requirements_trace_baseline.json

The baseline lists the numbers (`n`) of done items that had no check when this
check was added. It can only shrink: an entry whose item now has a check, or is
no longer done, must be removed. An entry the committed baseline (git HEAD, which in
CI is the PR's base) does not have is refused: add a check instead.
"""

import argparse
import json
import os
import pathlib
import subprocess
import sys


def missing(path: pathlib.Path) -> list:
    items = json.loads(path.read_text(encoding="utf-8"))["items"]
    return [
        str(x["n"])
        for x in items
        if x.get("status") == "done" and not x.get("checks")
    ]


def no_hook_git_env() -> dict:
    """A git hook hands over GIT_DIR, which makes ./name resolve from the wrong folder."""
    drop = ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE")
    return {k: v for k, v in os.environ.items() if k not in drop}


def committed(baseline: pathlib.Path):
    """The baseline as committed at HEAD, or None when git has none (first add)."""
    r = subprocess.run(
        ["git", "show", f"HEAD:./{baseline.name}"],
        cwd=baseline.resolve().parent,
        env=no_hook_git_env(),
        capture_output=True,
        check=False,
    )
    return json.loads(r.stdout.decode("utf-8")) if r.returncode == 0 else None


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("requirements", type=pathlib.Path)
    ap.add_argument("--baseline", type=pathlib.Path)
    args = ap.parse_args()
    now = missing(args.requirements)
    allowed = (
        json.loads(args.baseline.read_text(encoding="utf-8"))
        if args.baseline
        else []
    )
    bad = [
        f"{n}: done but no check in its checks" for n in now if n not in allowed
    ]
    before = committed(args.baseline) if args.baseline else None
    if before is not None:
        bad += [
            f"{n}: added to the baseline; it can only shrink, add a check instead"
            for n in allowed
            if n not in before
        ]
    bad += [
        f"remove {n} from the baseline: it is no longer a done item without a check"
        for n in allowed
        if n not in now
    ]
    print(  # noqa: T201
        "\n".join(bad)
        or f"ok ({len(now)} known done items without a check, none new)"
    )
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
