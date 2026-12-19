"""Check that staged files Prettier supports are already formatted.

Check only: the staged blob goes to Prettier on stdin and the output is
compared with it. Nothing in the working tree or the index is touched.
Python is left to `ruff format`, because the app's JS/CSS/HTML live inside
Python strings.
"""

import json
import posixpath
import shlex
import shutil
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor

import staged

SUPPORTED = {
    ".js",
    ".mjs",
    ".cjs",
    ".ts",
    ".css",
    ".html",
    ".json",
    ".md",
    ".yml",
    ".yaml",
}
PRETTIER = staged.SCRIPT_DIR / "node_modules" / ".bin" / "prettier"
TIMEOUT_SECONDS = 60
FIX_FILES_PER_LINE = 10
FIX_LINES_SHOWN = 5


def pinned_version():
    package = json.loads((staged.SCRIPT_DIR / "package.json").read_text())
    return package["devDependencies"]["prettier"]


def install_hint(reason):
    where = shlex.quote(str(staged.SCRIPT_DIR))
    return (
        f"{reason}\nInstall it once (needs Node.js 18 or newer), then commit again:\n"
        f"  cd {where} && npm ci"
    )


def prettier_problem(version):
    if shutil.which("node") is None:
        return "Node.js is not installed or not on PATH."
    if not PRETTIER.exists():
        return f"Prettier {version} is not installed."
    r = subprocess.run(
        [str(PRETTIER), "--version"], capture_output=True, text=True
    )
    found = r.stdout.strip()
    if r.returncode != 0 or found != version:
        return f"Prettier {found or 'did not run'} is installed but package.json pins {version}."
    return None


def run_prettier(project_dir, rel_path, data):
    r = subprocess.run(
        [str(PRETTIER), "--stdin-filepath", rel_path],
        input=data,
        capture_output=True,
        cwd=project_dir,
        timeout=TIMEOUT_SECONDS,
    )
    return r.returncode, r.stdout, r.stderr.decode("utf-8", errors="replace")


def first_error_line(stderr):
    for line in stderr.splitlines():
        line = line.strip()
        if line.startswith("[error]"):
            line = line[len("[error]") :].strip()
        if line:
            return line
    return "unknown error"


def check_files(files, project_dir, prefix):
    blobs = staged.read_blobs([f.sha for f in files])

    def one(f):
        rel = staged.in_project(f.path, prefix) or f.path
        code, out, err = run_prettier(project_dir, rel, blobs[f.sha])
        if code != 0:
            return f, rel, first_error_line(err)
        return f, rel, None if out == blobs[f.sha] else ""

    with ThreadPoolExecutor(max_workers=8) as pool:
        return list(pool.map(one, files))


def report(results, project_dir):
    unformatted = [(f, rel) for f, rel, state in results if state == ""]
    unparsable = [(f, rel, state) for f, rel, state in results if state]
    n = len(unformatted) + len(unparsable)
    staged.say(
        f"pre-commit blocked: Prettier found {n} staged file{'s' if n != 1 else ''} "
        "not formatted or not parsable. This hook only checks; nothing was changed."
    )
    for f, _rel in unformatted:
        staged.say(f"  {f.path}")
    for f, _rel, why in unparsable:
        staged.say(f"  {f.path}  cannot parse: {why}")
    if unformatted:
        staged.say("")
        staged.say("Fix the formatting with:")
        rels = [rel for _f, rel in unformatted]
        chunks = [
            rels[i : i + FIX_FILES_PER_LINE]
            for i in range(0, len(rels), FIX_FILES_PER_LINE)
        ]
        for chunk in chunks[:FIX_LINES_SHOWN]:
            staged.say(
                f"  cd {shlex.quote(str(project_dir))} && "
                f"tools/precommit/node_modules/.bin/prettier --write {shlex.join(chunk)}"
            )
        hidden = sum(len(c) for c in chunks[FIX_LINES_SHOWN:])
        if hidden:
            staged.say(f"  (same command for the other {hidden} files)")
        staged.say("then `git add` those files and commit again.")
    if unparsable:
        staged.say(
            "Files Prettier cannot parse have a syntax error in them: fix it by hand."
        )


def main():
    top = staged.repo_top()
    prefix = staged.project_prefix(top)
    project_dir = top / prefix
    files = [
        f
        for f in staged.staged_files(top, prefix)
        if posixpath.splitext(f.path)[1].lower() in SUPPORTED
    ]
    if not files:
        return 0
    version = pinned_version()
    problem = prettier_problem(version)
    if problem:
        shown = "\n".join(f"  {f.path}" for f in files[:5])
        more = f"\n  ... and {len(files) - 5} more" if len(files) > 5 else ""
        staged.say(
            f"pre-commit blocked: {len(files)} staged file(s) need a Prettier check."
        )
        staged.say(shown + more)
        staged.say(install_hint(problem))
        return 1
    results = check_files(files, project_dir, prefix)
    if all(state is None for _f, _rel, state in results):
        return 0
    report(results, project_dir)
    return 1


if __name__ == "__main__":
    sys.exit(main())
