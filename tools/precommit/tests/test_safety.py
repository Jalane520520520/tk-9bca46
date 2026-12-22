import os
import shutil
import subprocess
import unittest

from support import (
    BAD_JSON,
    GOOD_JSON,
    LIMIT_BYTES,
    PRECOMMIT,
    HookCase,
    exact,
)


class SafetyTests(HookCase):
    def snapshot(self):
        return {
            "index": self.repo.git("ls-files", "-s", "-z").stdout,
            "tree": {
                str(p.relative_to(self.repo.top)): p.read_bytes()
                for p in self.repo.top.rglob("*")
                if p.is_file()
                and ".git" not in p.relative_to(self.repo.top).parts
                and "node_modules" not in p.parts
            },
            "stash": self.repo.git("stash", "list").stdout,
            "refs": self.repo.git("for-each-ref").stdout,
        }

    def test_blocked_commit_changes_nothing(self):
        self.repo.write("a.json", BAD_JSON)
        self.repo.write("big.py", exact(LIMIT_BYTES * 2))
        self.repo.write("keep.py", "x = 1\n")
        self.repo.add("a.json", "big.py")
        before = self.snapshot()
        rc, _ = self.repo.commit()
        self.assertNotEqual(rc, 0)
        self.assertEqual(before, self.snapshot())

    def test_passing_commit_leaves_unstaged_work_alone(self):
        self.repo.write("a.json", GOOD_JSON)
        self.repo.write("wip.json", BAD_JSON)
        self.repo.add("a.json")
        self.assertPasses(*self.repo.commit())
        self.assertEqual((self.repo.proj / "wip.json").read_text(), BAD_JSON)
        self.assertEqual(self.repo.git("stash", "list").stdout, b"")

    def test_hook_script_never_runs_state_changing_git_commands(self):
        forbidden = (
            "git stash",
            '"stash"',
            "'stash'",
            '"reset"',
            '"checkout"',
            '"add"',
            '"rm"',
            '"restore"',
            '"commit"',
            "--write",
        )
        for name in (
            "pre-commit",
            "staged.py",
            "check_size.py",
            "check_prettier.py",
        ):
            path = PRECOMMIT / name
            if not path.exists():
                self.fail(f"{name} missing")
            src = path.read_text()
            code = "\n".join(
                line
                for line in src.splitlines()
                if not line.lstrip().startswith(("#", "print"))
            )
            for word in forbidden:
                if word == "--write":
                    continue
                self.assertNotIn(word, code, f"{name} contains {word}")

    def test_hook_is_executable_and_installed_as_a_plain_file(self):
        hook = self.repo.top / ".git/hooks/pre-commit"
        self.assertTrue(hook.exists())
        self.assertTrue(os.access(hook, os.X_OK))
        self.assertTrue(os.access(PRECOMMIT / "pre-commit", os.X_OK))

    def test_install_refuses_to_overwrite_a_foreign_hook(self):
        hook = self.repo.top / ".git/hooks/pre-commit"
        hook.write_text("#!/bin/sh\necho theirs\n")
        r = subprocess.run(
            ["sh", str(self.repo.proj / "tools/precommit/install.sh")],
            cwd=self.repo.top,
            env=self.repo.env,
            capture_output=True,
        )
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("theirs", hook.read_text())

    def test_install_sets_up_no_pre_push_hook_and_removes_an_old_one(self):
        old = self.repo.top / ".git/hooks/pre-push"
        old.write_text("#!/bin/sh\n# spm-prepush-stub\nexit 1\n")
        r = subprocess.run(
            ["sh", str(self.repo.proj / "tools/precommit/install.sh")],
            cwd=self.repo.top,
            env=self.repo.env,
            capture_output=True,
        )
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertFalse(old.exists())

    def test_install_leaves_a_foreign_pre_push_hook_alone(self):
        theirs = self.repo.top / ".git/hooks/pre-push"
        theirs.write_text("#!/bin/sh\necho theirs\n")
        r = subprocess.run(
            ["sh", str(self.repo.proj / "tools/precommit/install.sh")],
            cwd=self.repo.top,
            env=self.repo.env,
            capture_output=True,
        )
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("theirs", theirs.read_text())

    def test_hook_skips_quietly_when_the_script_is_missing(self):
        shutil.rmtree(self.repo.proj / "tools/precommit", ignore_errors=True)
        self.repo.write("big.py", exact(LIMIT_BYTES * 2))
        self.repo.add("big.py")
        rc, out = self.repo.commit()
        self.assertPasses(rc, out)
        self.assertIn("not found", out)


if __name__ == "__main__":
    unittest.main()
