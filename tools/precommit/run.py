"""Runs every pre-commit check in parallel and blocks the commit if one fails.

Same shape as the course repo (scripts/pre-commit.sh): each check is named in
package.json "scripts"; failing checks print their log, passing checks print
nothing; any failure blocks. New compared with the course: after every run one
line per check with its seconds and the total, and "OVER 3 s" on anything slower
than 3.0 s. That mark is only a warning; only a failed check blocks.

Check only: nothing here writes, stashes or re-stages. It looks only at files
staged under the project folder, so a commit that touches nothing there ends at
once without printing anything.

package.json:
  "scripts"       "check:<name>": the command, run from the project folder.
                  {files} becomes the matching staged files, quoted.
  "spm-precommit" {"globs": {"check:<name>": ["*.py", ...]}} the check runs
                  only when a staged file matches one of its patterns
                  (relative to the project folder; * also matches /).
                  A check with no entry runs on every commit.
"""

import fnmatch
import json
import os
import shlex
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import staged

HERE = Path(__file__).resolve().parent
OVER_SECONDS = 3.0
HARD_TIMEOUT = 120
PREFIX = "check:"


def load_config(path):
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    commands = {
        key: value
        for key, value in data.get("scripts", {}).items()
        if key.startswith(PREFIX)
    }
    globs = data.get("spm-precommit", {}).get("globs", {})
    return commands, globs


def matching(files, patterns):
    return [
        f for f in files if any(fnmatch.fnmatchcase(f, p) for p in patterns)
    ]


def plan(commands, globs, files):
    """[(key, command, matched files or None)] for checks that apply."""
    todo = []
    for key, command in commands.items():
        patterns = globs.get(key)
        if patterns is None:
            matched = list(files)
        else:
            matched = matching(files, patterns)
            if not matched:
                continue
        if "{files}" in command:
            command = command.replace(
                "{files}", " ".join(shlex.quote(f) for f in matched)
            )
        todo.append((key, command, matched))
    return todo


def tool_env():
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
    extra = [
        os.environ.get("TOOLS_BIN", ""),
        str(HERE / "node_modules" / ".bin"),
    ]
    env["PATH"] = os.pathsep.join(
        [p for p in extra if p] + [env.get("PATH", "")]
    )
    return env


def run_one(job, cwd, env):
    key, command, _matched = job
    note = Path(env["SPM_NOTE_DIR"]) / label(key)
    start = time.monotonic()
    try:
        r = subprocess.run(
            ["sh", "-c", command],
            cwd=cwd,
            env=dict(env, SPM_PRECOMMIT_NOTE=str(note)),
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            timeout=HARD_TIMEOUT,
        )
        code, log = r.returncode, r.stdout.decode(errors="replace")
    except subprocess.TimeoutExpired:
        code, log = 1, f"timed out after {HARD_TIMEOUT} s\n"
    if code == 127:
        log += (
            "A tool is not installed (see requirements-check.txt; "
            "TOOLS_BIN may point at its folder).\n"
        )
    text = note.read_text(encoding="utf-8") if note.exists() else ""
    return key, command, code, log, time.monotonic() - start, text


def label(key):
    return key[len(PREFIX) :]


def table(rows, skipped, total):
    lines = []
    names = [label(k) for k, *_ in rows] + [label(k) for k in skipped]
    width = max(len(n) for n in names + ["total"])
    for key, _command, code, _log, secs, note in rows:
        mark = "  OVER 3 s" if secs > OVER_SECONDS else ""
        state = "ok    " if code == 0 else "FAILED"
        lines.append(f"  {state}  {label(key):<{width}}  {secs:5.2f} s{mark}")
        lines += [f"          {n}" for n in note.splitlines()]
    for key in skipped:
        lines.append(f"  skip    {label(key):<{width}}  not needed")
    mark = "  OVER 3 s" if total > OVER_SECONDS else ""
    lines.append(f"  total   {'':<{width}}  {total:5.2f} s{mark}")
    return "\n".join(lines)


def main():
    start = time.monotonic()
    top = staged.repo_top()
    prefix = staged.project_prefix(top)
    root = Path(top) / prefix
    cut = prefix + "/" if prefix else ""
    files = [
        s.path[len(cut) :]
        for s in staged.staged_files(top, prefix)
        if s.path.startswith(cut)
    ]
    if not files:
        return 0
    commands, globs = load_config(HERE / "package.json")
    todo = plan(commands, globs, files)
    skipped = [k for k in commands if k not in {t[0] for t in todo}]
    with tempfile.TemporaryDirectory() as notes:
        env = dict(tool_env(), SPM_NOTE_DIR=notes)
        with ThreadPoolExecutor(max_workers=max(len(todo), 1)) as pool:
            rows = list(pool.map(lambda job: run_one(job, root, env), todo))
    failed = [r for r in rows if r[2] != 0]
    for key, command, _code, log, _secs, _note in failed:
        sys.stdout.write(f"FAILED {label(key)}: {command[:200]}\n{log}\n")
    total = time.monotonic() - start
    sys.stdout.write(
        f"pre-commit: {len(files)} staged file(s) in {prefix or '.'}\n"
    )
    sys.stdout.write(table(rows, skipped, total) + "\n")
    if failed:
        names = ", ".join(label(r[0]) for r in failed)
        sys.stdout.write(
            f"pre-commit blocked the commit: {names}. "
            "In an emergency: git commit --no-verify\n"
        )
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
