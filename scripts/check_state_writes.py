"""Usage: python check_state_writes.py <file or folder>...

Rule state-file-written-in-place: every file the app saves goes through the one
atomic helper, spm_report/atomic.py write_atomic (temp file, fsync, os.replace),
so an interrupted save can never leave a half or empty file (ticket 22).

Reported anywhere except spm_report/atomic.py:
  open / io.open / codecs.open with a mode that truncates or overwrites
    (any mode with "w", "x" or "+" except append "a+"), by position or mode=
  X.open(mode) on a path, same modes
  os.open(path, flags) with O_WRONLY, O_RDWR or O_TRUNC
  a mode or flags that is not written out (a name, an f-string): it may write
  any of these under another name (import os as o; from io import open as x)
  X.write_text(...) and X.write_bytes(...), whatever X is called
Reading is not reported. Appending ("a", "a+", O_APPEND alone) is not reported either:
it adds to the end and never truncates, so a crash cannot empty the file. There is no silencing comment and no
skip list: a write that is reported is moved to write_atomic.
"""

import ast
import pathlib
import sys
import warnings

RULE = "state-file-written-in-place"
MESSAGE = (
    "Save through spm_report.atomic.write_atomic. "
    "A crash mid-write must not leave a half file."
)
HELPER = ("spm_report", "atomic.py")
OS_WRITE_FLAGS = {"O_WRONLY", "O_RDWR", "O_TRUNC"}


UNKNOWN = object()  # a mode or flags that is not written out; it may write
OPENERS = ("os", "io", "codecs")


def _mode(node: ast.Call, position: int) -> object:
    """The literal mode; None when none is given (read); UNKNOWN when not a literal."""
    given = [kw.value for kw in node.keywords if kw.arg == "mode"]
    if len(node.args) > position:
        given.append(node.args[position])
    if not given:
        return None
    m = given[0]
    return m.value if isinstance(m, ast.Constant) else UNKNOWN


def _writes(mode: object) -> bool:
    if mode is UNKNOWN:
        return True
    if not isinstance(mode, str):
        return False
    if "a" in mode:
        return False  # appending adds to the end; it never truncates
    return "w" in mode or "x" in mode or "+" in mode


def _os_flags_write(node: ast.Call) -> bool:
    given = [kw.value for kw in node.keywords if kw.arg == "flags"]
    flags = node.args[1] if len(node.args) > 1 else (given or [None])[0]
    if flags is None:
        return False
    names = set()
    for n in ast.walk(flags):
        if isinstance(n, ast.Attribute):
            names.add(n.attr)
        elif isinstance(n, ast.Name):
            names.add(n.id)
        elif not isinstance(n, (ast.BinOp, ast.BitOr, ast.Constant, ast.Load)):
            return True  # a call or other expression: cannot tell
    if names & OS_WRITE_FLAGS:
        return True
    modules = {n.id for n in ast.walk(flags) if isinstance(n, ast.Name)} - {
        a.value.id
        for a in ast.walk(flags)
        if isinstance(a, ast.Attribute) and isinstance(a.value, ast.Name)
    }
    return any(
        not x.startswith("O_") for x in modules
    )  # a variable may hold O_WRONLY


def _module_names(node: ast.Import) -> dict:
    return {a.asname or a.name: a.name for a in node.names if a.name in OPENERS}


def _open_names(node: ast.ImportFrom) -> dict:
    if node.module not in (*OPENERS, "builtins"):
        return {}
    kind = "builtin" if node.module == "builtins" else node.module
    return {a.asname or a.name: kind for a in node.names if a.name == "open"}


def aliases(tree: ast.AST) -> tuple[dict, dict]:
    """(module name -> os/io/codecs, function name -> os/io/codecs/builtin) for open."""
    modules = {m: m for m in OPENERS}
    functions = {"open": "builtin"}
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            modules.update(_module_names(node))
        elif isinstance(node, ast.ImportFrom):
            functions.update(_open_names(node))
    return modules, functions


def _opens_for_write(kind: str, node: ast.Call) -> bool:
    return _os_flags_write(node) if kind == "os" else _writes(_mode(node, 1))


def is_write_call(node: ast.Call, names: tuple[dict, dict] = ({}, {})) -> bool:
    modules = {**{m: m for m in OPENERS}, **names[0]}
    functions = {"open": "builtin", **names[1]}
    func = node.func
    if isinstance(func, ast.Name):
        kind = functions.get(func.id)
        return kind is not None and _opens_for_write(kind, node)
    if not isinstance(func, ast.Attribute):
        return False
    if func.attr in ("write_text", "write_bytes"):
        return True
    if func.attr != "open":
        return False
    owner = func.value.id if isinstance(func.value, ast.Name) else None
    if owner in modules:
        return _opens_for_write(modules[owner], node)
    # Path.open(mode); other X.open (Image.open, webbrowser.open) take a path first, so a
    # non-literal first argument says nothing; a non-literal mode= still may write.
    mode = _mode(node, 0)
    if mode is UNKNOWN and not any(kw.arg == "mode" for kw in node.keywords):
        return False
    return _writes(mode)


def is_helper(path: pathlib.Path) -> bool:
    return path.parts[-2:] == HELPER


def findings(path: pathlib.Path) -> list[str]:
    if is_helper(path):
        return []
    text = path.read_text(encoding="utf-8", errors="replace")
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", SyntaxWarning)
        try:
            tree = ast.parse(text)
        except SyntaxError:
            return []  # ruff reports syntax errors
    names = aliases(tree)
    found = [
        f"{path}:{node.lineno}:{node.col_offset + 1}: {RULE}: {MESSAGE}"
        for node in ast.walk(tree)
        if isinstance(node, ast.Call) and is_write_call(node, names)
    ]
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
    found = []
    for path in python_files(argv):
        found += findings(path)
    for line in found:
        sys.stdout.write(line + "\n")
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
