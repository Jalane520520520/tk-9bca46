"""Read-only access to the files git is about to commit.

The hook runs with GIT_INDEX_FILE pointing at a temporary index during
`git commit -- <paths>`, so everything here goes through git plumbing and
never looks at the working tree for file content.
"""

import os
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
BINARY_SNIFF_BYTES = 8000
SKIPPED_MODES = {"120000", "160000"}


@dataclass(frozen=True)
class Staged:
    path: str
    sha: str


def _git(*args, data=None, cwd=None):
    env = dict(os.environ, GIT_LITERAL_PATHSPECS="1")
    r = subprocess.run(
        ["git", *args],
        input=data,
        capture_output=True,
        env=env,
        cwd=cwd or SCRIPT_DIR,
    )
    if r.returncode != 0:
        sys.stderr.write(r.stderr.decode(errors="replace"))
        raise SystemExit(f"pre-commit: git {args[0]} failed")
    return r.stdout


def repo_top():
    # In a linked worktree git hands the hook GIT_DIR, and with GIT_DIR set
    # --show-toplevel answers the current folder. Find the top from this file's folder.
    env = {
        k: v
        for k, v in os.environ.items()
        if k not in ("GIT_DIR", "GIT_WORK_TREE")
    }
    r = subprocess.run(
        ["git", "rev-parse", "--show-toplevel"],
        capture_output=True,
        env=env,
        cwd=SCRIPT_DIR,
    )
    if r.returncode != 0:
        sys.stderr.write(r.stderr.decode(errors="replace"))
        raise SystemExit("pre-commit: git rev-parse failed")
    out = r.stdout.decode().strip()
    return Path(os.path.realpath(out))


def project_prefix(top):
    """Project folder relative to the repo top; "" when it IS the top (GitHub)."""
    project = SCRIPT_DIR.parent.parent
    rel = project.relative_to(top).as_posix()
    return "" if rel == "." else rel


def in_project(path, prefix):
    """A repo-top path as a project path; None when it is outside the project."""
    if not prefix:
        return path
    cut = prefix + "/"
    return path[len(cut) :] if path.startswith(cut) else None


def staged_files(top, prefix, tracked=False):
    """Added, copied, modified or type-changed files under prefix.

    prefix is relative to the repo top, so git runs from the top: the answer
    must not depend on the folder the script was started from.
    """
    if tracked:
        raw = _git("ls-files", "-s", "-z", "--", prefix or ".", cwd=top)
        found = []
        for entry in raw.split(b"\0"):
            if not entry:
                continue
            meta, path = entry.split(b"\t", 1)
            mode, sha, _stage = meta.decode().split()
            if mode not in SKIPPED_MODES:
                found.append(Staged(_text(path), sha))
        return found
    raw = _git(
        "diff",
        "--cached",
        "--raw",
        "-z",
        "--no-renames",
        "--no-abbrev",
        "--no-ext-diff",
        "--diff-filter=ACMT",
        "--",
        prefix or ".",
        cwd=top,
    )
    parts = raw.split(b"\0")
    found = []
    for meta, path in zip(parts[0::2], parts[1::2]):
        _old_mode, new_mode, _old_sha, new_sha, _status = (
            meta.lstrip(b":").decode().split()
        )
        if new_mode not in SKIPPED_MODES:
            found.append(Staged(_text(path), new_sha))
    return found


def blob_sizes(shas):
    if not shas:
        return {}
    out = _git(
        "cat-file", "--batch-check", data="\n".join(shas).encode() + b"\n"
    )
    sizes = {}
    for line in out.decode().splitlines():
        sha, _kind, size = line.split()
        sizes[sha] = int(size)
    return sizes


def read_blobs(shas):
    shas = list(dict.fromkeys(shas))
    if not shas:
        return {}
    out = _git("cat-file", "--batch", data="\n".join(shas).encode() + b"\n")
    blobs, pos = {}, 0
    for sha in shas:
        end = out.index(b"\n", pos)
        _sha, _kind, size = out[pos:end].split()
        start = end + 1
        blobs[sha] = out[start : start + int(size)]
        pos = start + int(size) + 1
    return blobs


def is_binary(data):
    return b"\0" in data[:BINARY_SNIFF_BYTES]


def _text(raw):
    return raw.decode("utf-8", errors="surrogateescape")


def say(message=""):
    sys.stderr.buffer.write((message + "\n").encode("utf-8", errors="replace"))
    sys.stderr.flush()
