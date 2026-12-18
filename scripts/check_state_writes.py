"""Usage: python check_state_writes.py [--disable-nosem] <file or folder>...

The one rule of semgrep-rules.yml (state-file-written-in-place), as a plain
Python check that starts in milliseconds so the pre-commit hook can run it.
semgrep (scripts/check-commit.sh) stays the reference; the hook and CI compare.

It reports open(x, "w" or "wb", ...), and X.write_text(...) / X.write_bytes(...)
unless X is literally `tmp`. A `# nosemgrep: state-file-written-in-place`
comment on the line of the call or the line above silences it, as in semgrep.
"""

import ast
import pathlib
import sys
import warnings

RULE = "state-file-written-in-place"
MESSAGE = (
    "Write to a temp file, then os.replace it. "
    "A crash mid-write must not leave a half file."
)


def is_write_call(node: ast.Call) -> bool:
    func = node.func
    if isinstance(func, ast.Name) and func.id == "open":
        return (
            len(node.args) >= 2
            and isinstance(node.args[1], ast.Constant)
            and node.args[1].value in ("w", "wb")
        )
    if isinstance(func, ast.Attribute) and func.attr in (
        "write_text",
        "write_bytes",
    ):
        owner = func.value
        return not (isinstance(owner, ast.Name) and owner.id == "tmp")
    return False


def silenced(lines: list[str], lineno: int) -> bool:
    for no in (lineno, lineno - 1):
        if 1 <= no <= len(lines) and "nosemgrep" in lines[no - 1]:
            if RULE in lines[no - 1] or "nosemgrep:" not in lines[no - 1]:
                return True
    return False


def findings(path: pathlib.Path, disable_nosem: bool = False) -> list[str]:
    text = path.read_text(encoding="utf-8", errors="replace")
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", SyntaxWarning)
        try:
            tree = ast.parse(text)
        except SyntaxError:
            return []  # ruff reports syntax errors
    lines = text.splitlines()
    found = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and is_write_call(node):
            if disable_nosem or not silenced(lines, node.lineno):
                found.append(
                    f"{path}:{node.lineno}:{node.col_offset + 1}: "
                    f"{RULE}: {MESSAGE}"
                )
    return sorted(found)


def python_files(args: list[str]) -> list[pathlib.Path]:
    files = []
    for arg in args:
        p = pathlib.Path(arg)
        if p.is_dir():
            files += [
                f
                for f in sorted(p.rglob("*.py"))
                if "__pycache__" not in f.parts
            ]
        elif p.suffix == ".py":
            files.append(p)
    return files


def main(argv: list[str]) -> int:
    disable_nosem = "--disable-nosem" in argv
    args = [a for a in argv if a != "--disable-nosem"]
    found = []
    for path in python_files(args):
        found += findings(path, disable_nosem)
    for line in found:
        sys.stdout.write(line + "\n")
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
