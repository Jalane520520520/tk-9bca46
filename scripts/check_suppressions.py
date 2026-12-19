"""Usage:
python check_suppressions.py <package-dir> --baseline suppressions_baseline.json
python check_suppressions.py <package-dir> --write-baseline suppressions_baseline.json

Counts the comments that switch a check off (`# noqa: CODE`, bare `# noqa`,
`# pyright: ignore`, `# type: ignore`, `# nosemgrep`) in the package, by kind.
A count may fall but never rise: a new suppression fails the check, so a
suppression is a decision somebody reviews and not a way to pass.
"""

import argparse
import io
import json
import pathlib
import re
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
    bad = [
        f"{k}: {v} found, baseline {allowed.get(k, 0)}"
        for k, v in sorted(now.items())
        if v > allowed.get(k, 0)
    ]
    fewer = sum(max(allowed.get(k, 0) - now.get(k, 0), 0) for k in allowed)
    print(  # noqa: T201
        "\n".join(bad)
        or f"ok ({sum(now.values())} suppressions, none new"
        + (f"; {fewer} fewer than the baseline, lower it)" if fewer else ")")
    )
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main())
