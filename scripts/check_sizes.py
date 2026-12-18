"""Usage:
python check_sizes.py <package-dir> --baseline sizes_baseline.json
python check_sizes.py <package-dir> --write-baseline sizes_baseline.json
"""

import argparse
import ast
import json
import pathlib
import sys
import warnings

MAX_FILE, MAX_FUNC = 500, 50


def parse_quietly(text: str) -> ast.AST:
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", SyntaxWarning)
        return ast.parse(text)


def offenders(root: pathlib.Path) -> dict:
    found = {}
    for path in sorted(root.rglob("*.py")):  # noqa: PLR1702
        if "__pycache__" in path.parts:
            continue
        text = path.read_text(encoding="utf-8", errors="replace")
        lines = text.count("\n") + 1
        if lines > MAX_FILE:
            found[str(path)] = lines
        for node in ast.walk(parse_quietly(text)):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                size = node.end_lineno - node.lineno + 1
                if size > MAX_FUNC:
                    found[f"{path}::{node.name}"] = size
    return found


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("root", type=pathlib.Path)
    ap.add_argument("--baseline", type=pathlib.Path)
    ap.add_argument("--write-baseline", type=pathlib.Path)
    args = ap.parse_args()
    now = offenders(args.root)
    if args.write_baseline:
        args.write_baseline.write_text(
            json.dumps(now, indent=1, sort_keys=True), encoding="utf-8"
        )
        print(  # noqa: T201
            f"baseline: {len(now)} offenders ({sum('::' not in k for k in now)} files, {sum('::' in k for k in now)} functions)"
        )
        return 0
    allowed = (
        json.loads(args.baseline.read_text(encoding="utf-8"))
        if args.baseline
        else {}
    )
    bad = [
        f"{k}: {v} lines, limit {MAX_FUNC if '::' in k else MAX_FILE}"
        for k, v in now.items()
        if v > allowed.get(k, 0)
    ]
    print(  # noqa: T201
        "\n".join(bad) or f"ok ({len(now)} known offenders, none new or longer)"
    )
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
