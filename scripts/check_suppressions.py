"""Usage:
python check_suppressions.py <package-dir> --baseline suppressions_baseline.json
python check_suppressions.py <package-dir> --write-baseline suppressions_baseline.json

Counts the comments that switch a check off (`# noqa: CODE`, bare `# noqa`,
`# pyright: ignore`, `# type: ignore`, `# nosemgrep`) in the package, by kind.
Every kind has its own count, and each count may fall but never rise. A total
that falls does not pay for a kind that rises. Three things fail the check:
a kind above its baseline (a new suppression), a kind below its baseline (lower
the baseline, so no slack is left to grow into), and a baseline file that raises
a kind over the one committed at git HEAD (in CI, the PR's base).
"""

import argparse
import io
import json
import os
import pathlib
import re
import subprocess
import tokenize
from collections import Counter

CODES = re.compile(r"[A-Z]+[0-9]+")


def kinds(comment: str):
    """The names of the checks one comment switches off."""
    found = []
    for m in re.finditer(r"noqa(?::\s*([A-Z0-9, ]+))?", comment):
        codes = CODES.findall(m.group(1) or "")
        found += [f"noqa:{c}" for c in codes] or ["noqa"]
    if "pyright: ignore" in comment:
        found.append("pyright: ignore")
    if "type: ignore" in comment:
        found.append("type: ignore")
    if "nosemgrep" in comment:
        found.append("nosemgrep")
    return found


def count(root: pathlib.Path) -> Counter:
    total = Counter()
    for path in sorted(root.rglob("*.py")):
        if "__pycache__" in path.parts:
            continue
        text = path.read_text(encoding="utf-8", errors="replace")
        for tok in tokenize.generate_tokens(io.StringIO(text).readline):
            if tok.type == tokenize.COMMENT:
                total.update(kinds(tok.string))
    return total


def committed(baseline: pathlib.Path):
    """The baseline as committed at git HEAD, or None when git has none."""
    drop = ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE")
    r = subprocess.run(
        ["git", "show", f"HEAD:./{baseline.name}"],
        cwd=baseline.resolve().parent,
        env={k: v for k, v in os.environ.items() if k not in drop},
        capture_output=True,
        check=False,
    )
    return json.loads(r.stdout.decode("utf-8")) if r.returncode == 0 else None


def problems(now: Counter, allowed: dict, before) -> list:
    bad = [
        f"{k}: {v} found, baseline {allowed.get(k, 0)}"
        for k, v in sorted(now.items())
        if v > allowed.get(k, 0)
    ]
    bad += [
        f"lower {k} in the baseline to {now.get(k, 0)} (it is {v})"
        for k, v in sorted(allowed.items())
        if v > now.get(k, 0)
    ]
    if before is not None:
        bad += [
            f"{k}: {v} in the baseline, {before.get(k, 0)} in the committed baseline; it can only fall"
            for k, v in sorted(allowed.items())
            if v > before.get(k, 0)
        ]
    return bad


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("root", type=pathlib.Path)
    ap.add_argument("--baseline", type=pathlib.Path)
    ap.add_argument("--write-baseline", type=pathlib.Path)
    args = ap.parse_args()
    now = count(args.root)
    if args.write_baseline:
        args.write_baseline.write_text(
            json.dumps(dict(now), indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
        print(f"baseline: {sum(now.values())} suppressions")  # noqa: T201
        return 0
    allowed = (
        json.loads(args.baseline.read_text(encoding="utf-8"))
        if args.baseline
        else {}
    )
    before = committed(args.baseline) if args.baseline else None
    bad = problems(now, allowed, before)
    print(  # noqa: T201
        "\n".join(bad) or f"ok ({sum(now.values())} suppressions, none new)"
    )
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main())
