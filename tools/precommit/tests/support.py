"""Shared fixtures for the pre-commit hook tests: a throwaway repo per test.

Run all tests from the project folder with:

    python3 -m unittest discover -s tools/precommit/tests -v
"""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

PRECOMMIT = Path(__file__).resolve().parent.parent
PROJECT = PRECOMMIT.parent.parent
sys.path.insert(0, str(PRECOMMIT))

import check_mechanical  # noqa: E402
import run as run  # noqa: E402  (the tests take it from here)

SEMGREP = check_mechanical.FLAGS
semgrep_exe = check_mechanical.semgrep_exe


def semgrep_on(source, name, config, *extra):
    """(exit code, output) of Semgrep with `config` on `source`, saved as `name` in a
    scratch folder, with the flags the hook and CI use."""
    with tempfile.TemporaryDirectory() as scratch:
        path = Path(scratch) / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(source, encoding="utf-8")
        result = subprocess.run(
            [semgrep_exe(), "--config", str(config), *SEMGREP, *extra, name],
            cwd=scratch,
            capture_output=True,
            text=True,
            check=False,
        )
    return result.returncode, result.stdout + result.stderr


PROJ_REL = "Project/deal_0929_SPM客户"
LIMIT_BYTES = 5000 * 4

GIST_EDITORCONFIG = """root = true

[*]
charset = utf-8
end_of_line = lf
insert_final_newline = true
trim_trailing_whitespace = true
indent_style = space
indent_size = 4

[*.{ps1,bat,cmd}]
end_of_line = crlf

[*.{yml,yaml,json,toml}]
indent_size = 2

[*.md]
trim_trailing_whitespace = false
"""

GOOD_JSON = '{\n  "a": 1,\n  "b": [1, 2, 3]\n}\n'
BAD_JSON = '{"a":1,   "b":[1,2,3]}\n'
GOOD_MD = "# Title\n\n- one\n- two\n"
BAD_MD = "# Title\n\n\n\n*   one\n*   two\n"


def exact(n, header="# "):
    return header + "x" * (n - len(header) - 1) + "\n"


def sized_python(n_funcs, body_repeat):
    parts = ['"""module doc"""\n\n']
    for i in range(n_funcs):
        parts.append(f"def handler_{i}(x):\n")
        parts.append(f"    return '{'y' * body_repeat}'\n\n\n")
    return "".join(parts)


def test_package(keep=("check:size", "check:prettier")):
    """The real package.json cut down to the checks whose tools every machine has."""
    data = json.loads((PRECOMMIT / "package.json").read_text(encoding="utf-8"))
    data["scripts"] = {k: v for k, v in data["scripts"].items() if k in keep}
    globs = data["spm-precommit"]["globs"]
    data["spm-precommit"]["globs"] = {
        k: v for k, v in globs.items() if k in keep
    }
    return data


class Repo:
    def __init__(self, base, with_prettier=True, proj_rel=PROJ_REL):
        """proj_rel "" puts the project at the repo top, as in the GitHub repo."""
        self.top = Path(base) / "repo"
        self.top.mkdir()
        self.proj_rel = proj_rel
        self.proj = self.top / proj_rel
        self.env = dict(os.environ)
        # A developer's shell may set this and hide a hook that writes __pycache__
        # into the working tree; a CI runner does not set it. Test as CI runs.
        self.env.pop("PYTHONDONTWRITEBYTECODE", None)
        self.env.update(
            GIT_CONFIG_GLOBAL="/dev/null",
            GIT_CONFIG_NOSYSTEM="1",
            GIT_AUTHOR_NAME="t",
            GIT_AUTHOR_EMAIL="t@t",
            GIT_COMMITTER_NAME="t",
            GIT_COMMITTER_EMAIL="t@t",
        )
        self.git("init", "-q", "-b", "main")
        self.git("config", "core.quotepath", "true")
        target = self.proj / "tools" / "precommit"
        target.mkdir(parents=True)
        for name in (
            "pre-commit",
            "pre-push",
            "install.sh",
            "staged.py",
            "check_size.py",
            "check_prettier.py",
            "run.py",
            "package-lock.json",
            ".gitignore",
        ):
            if (PRECOMMIT / name).exists():
                shutil.copy2(PRECOMMIT / name, target / name)
        (target / "package.json").write_text(
            json.dumps(test_package(), indent=2) + "\n", encoding="utf-8"
        )
        for name in (".prettierrc.json", ".prettierignore"):
            shutil.copy2(PROJECT / name, self.proj / name)
        if with_prettier:
            os.symlink(PRECOMMIT / "node_modules", target / "node_modules")
        if (target / "install.sh").exists():
            subprocess.run(
                ["sh", str(target / "install.sh")],
                cwd=self.top,
                env=self.env,
                check=True,
                capture_output=True,
            )

    def git(self, *args, check=True):
        r = subprocess.run(
            ["git", *args],
            cwd=self.top,
            env=self.env,
            capture_output=True,
        )
        if check and r.returncode != 0:
            raise AssertionError(f"git {args} failed: {r.stderr.decode()}")
        return r

    def write(self, rel, content, project=True):
        path = (self.proj if project else self.top) / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        data = content if isinstance(content, bytes) else content.encode()
        path.write_bytes(data)
        return path

    def _base(self, project):
        return self.proj_rel + "/" if project and self.proj_rel else ""

    def add(self, *rels, project=True):
        base = self._base(project)
        self.git("add", "--", *[base + r for r in rels])

    def base_commit(self):
        self.git("add", "-A")
        self.git("commit", "-q", "--no-verify", "-m", "base", "--allow-empty")

    def commit(self, *paths, project=True):
        base = self._base(project)
        args = ["commit", "-q", "-m", "t"]
        if paths:
            args += ["--", *[base + p for p in paths]]
        r = self.git(*args, check=False)
        return r.returncode, (r.stdout + r.stderr).decode()

    def head(self):
        r = self.git("rev-parse", "-q", "--verify", "HEAD", check=False)
        return r.stdout.decode().strip()


class HookCase(unittest.TestCase):
    with_prettier = True
    proj_rel = PROJ_REL

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.repo = Repo(tmp.name, self.with_prettier, self.proj_rel)

    def assertBlocked(self, rc, out, *needles):
        self.assertNotEqual(rc, 0, out)
        for needle in needles:
            self.assertIn(needle, out)

    def assertPasses(self, rc, out):
        self.assertEqual(rc, 0, out)
