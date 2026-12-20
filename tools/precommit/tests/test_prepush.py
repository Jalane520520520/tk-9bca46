import os
import subprocess
import unittest

from support import PRECOMMIT, HookCase

PASSING = "#!/bin/sh\necho stub-check-ran TOOLS_BIN=${TOOLS_BIN-unset}\n"
FAILING = (
    "#!/bin/sh\n"
    "echo 'FAILED suite: pytest'\n"
    "echo 'test_x failed: boom'\n"
    "exit 1\n"
)


class PushCase(HookCase):
    """A repo with a bare remote and a stand-in check script."""

    with_prettier = False

    def setUp(self):
        super().setUp()
        r = self.repo
        self.remote = r.top.parent / "remote.git"
        subprocess.run(
            ["git", "init", "-q", "--bare", "-b", "main", str(self.remote)],
            env=r.env,
            check=True,
        )
        r.git("remote", "add", "origin", str(self.remote))
        self.set_check(PASSING)
        r.write("spm.txt", "one\n")

    def set_check(self, body):
        self.repo.write("scripts/check-push.sh", body)

    def push(self, *args, env=None):
        r = subprocess.run(
            ["git", "push", "-q", "origin", *args],
            cwd=self.repo.top,
            env=dict(self.repo.env, **(env or {})),
            capture_output=True,
        )
        return r.returncode, (r.stdout + r.stderr).decode()

    def commit_on(self, branch, project, rel="f.txt"):
        self.repo.git("checkout", "-q", "-B", branch, "main")
        self.repo.write(rel, "x\n", project=project)
        self.repo.add(rel, project=project)
        self.repo.commit(project=project)

    def remote_has(self, branch):
        r = subprocess.run(
            ["git", "rev-parse", "-q", "--verify", f"refs/heads/{branch}"],
            cwd=self.remote,
            env=self.repo.env,
            capture_output=True,
        )
        return r.returncode == 0


class PrePushTests(PushCase):
    def setUp(self):
        super().setUp()
        self.repo.write("other/a.txt", "one\n", project=False)
        self.repo.base_commit()
        self.push("main")

    def test_push_touching_the_project_runs_the_checks(self):
        self.commit_on("main", True)
        rc, out = self.push("main")
        self.assertPasses(rc, out)
        self.assertIn("stub-check-ran", out)
        self.assertIn("pre-push: total", out)

    def test_failing_check_blocks_the_push(self):
        self.set_check(FAILING)
        self.commit_on("main", True)
        rc, out = self.push("main")
        self.assertBlocked(
            rc,
            out,
            "test_x failed: boom",
            "blocked the push: suite",
        )
        self.assertNotIn("--no-verify", out)
        remote_head = subprocess.run(
            ["git", "rev-parse", "main"],
            cwd=self.remote,
            env=self.repo.env,
            capture_output=True,
        ).stdout
        self.assertNotEqual(
            remote_head, self.repo.git("rev-parse", "HEAD").stdout
        )

    def test_push_touching_only_other_folders_is_silent(self):
        self.set_check(FAILING)
        self.commit_on("main", False, "other/b.txt")
        rc, out = self.push("main")
        self.assertPasses(rc, out)
        self.assertEqual(out, "")

    def test_new_branch_touching_the_project_runs_the_checks(self):
        self.commit_on("feat", True)
        rc, out = self.push("feat")
        self.assertPasses(rc, out)
        self.assertIn("stub-check-ran", out)

    def test_new_branch_touching_other_folders_is_silent(self):
        self.set_check(FAILING)
        self.commit_on("feat", False, "other/b.txt")
        rc, out = self.push("feat")
        self.assertPasses(rc, out)
        self.assertEqual(out, "")

    def test_new_branch_is_compared_with_the_remote_default_branch(self):
        self.repo.git("remote", "set-head", "origin", "main")
        self.commit_on("feat", False, "other/b.txt")
        self.set_check(FAILING)
        rc, out = self.push("feat")
        self.assertPasses(rc, out)
        self.assertEqual(out, "")
        self.commit_on("feat2", True)
        self.set_check(PASSING)
        rc, out = self.push("feat2")
        self.assertIn("stub-check-ran", out)

    def test_first_push_to_an_empty_remote_counts_all_history(self):
        other = self.repo.top.parent / "empty.git"
        subprocess.run(
            ["git", "init", "-q", "--bare", str(other)],
            env=self.repo.env,
            check=True,
        )
        self.repo.git("remote", "add", "second", str(other))
        r = subprocess.run(
            ["git", "push", "-q", "second", "main"],
            cwd=self.repo.top,
            env=self.repo.env,
            capture_output=True,
        )
        self.assertEqual(r.returncode, 0)
        self.assertIn(b"stub-check-ran", r.stdout + r.stderr)

    def test_branch_deletion_is_skipped(self):
        self.commit_on("feat", True)
        self.assertPasses(*self.push("feat"))
        self.set_check(FAILING)
        rc, out = self.push("--delete", "feat")
        self.assertPasses(rc, out)
        self.assertEqual(out, "")
        self.assertFalse(self.remote_has("feat"))

    def test_two_refs_only_one_touches_the_project(self):
        self.commit_on("a", False, "other/b.txt")
        self.commit_on("b", True)
        rc, out = self.push("a", "b")
        self.assertPasses(rc, out)
        self.assertEqual(out.count("stub-check-ran"), 1)
        self.set_check(FAILING)
        self.commit_on("c", False, "other/c.txt")
        self.commit_on("d", True, "g.txt")
        rc, out = self.push("d", "c")
        self.assertBlocked(rc, out, "blocked the push")
        self.assertFalse(self.remote_has("c"))

    def test_two_refs_none_touches_the_project(self):
        self.set_check(FAILING)
        self.commit_on("a", False, "other/b.txt")
        self.commit_on("b", False, "other/c.txt")
        rc, out = self.push("a", "b")
        self.assertPasses(rc, out)
        self.assertEqual(out, "")

    def test_tools_bin_is_passed_through(self):
        self.commit_on("main", True)
        rc, out = self.push("main", env={"TOOLS_BIN": "/somewhere/bin"})
        self.assertPasses(rc, out)
        self.assertIn("TOOLS_BIN=/somewhere/bin", out)

    def test_missing_check_script_blocks_without_suggesting_a_bypass(self):
        (self.repo.proj / "scripts/check-push.sh").unlink()
        self.commit_on("main", True)
        rc, out = self.push("main")
        self.assertBlocked(rc, out, "not found")
        self.assertNotIn("--no-verify", out)

    def test_stub_forwards_to_the_tracked_script(self):
        stub = self.repo.top / ".git/hooks/pre-push"
        self.assertIn("# spm-prepush-stub", stub.read_text())
        self.assertTrue(os.access(stub, os.X_OK))
        self.assertTrue(os.access(PRECOMMIT / "pre-push", os.X_OK))

    def test_install_refuses_to_overwrite_a_foreign_hook(self):
        hook = self.repo.top / ".git/hooks/pre-push"
        hook.write_text("#!/bin/sh\necho theirs\n")
        r = subprocess.run(
            ["sh", str(self.repo.proj / "tools/precommit/install.sh")],
            cwd=self.repo.top,
            env=self.repo.env,
            capture_output=True,
        )
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("theirs", hook.read_text())
        self.assertIn(b"merge it by hand", r.stderr)

    def test_install_twice_changes_nothing(self):
        hooks = self.repo.top / ".git/hooks"
        before = {
            n: (hooks / n).read_bytes() for n in ("pre-commit", "pre-push")
        }
        r = subprocess.run(
            ["sh", str(self.repo.proj / "tools/precommit/install.sh")],
            cwd=self.repo.top,
            env=self.repo.env,
            capture_output=True,
        )
        self.assertEqual(r.returncode, 0, r.stderr)
        for name, data in before.items():
            self.assertEqual((hooks / name).read_bytes(), data)

    def test_stub_skips_when_the_tracked_script_is_missing(self):
        (self.repo.proj / "tools/precommit/pre-push").unlink()
        self.set_check(FAILING)
        self.commit_on("main", True)
        rc, out = self.push("main")
        self.assertPasses(rc, out)
        self.assertIn("not found on this branch", out)

    def test_hook_script_never_changes_the_repo(self):
        code = (PRECOMMIT / "pre-push").read_text()
        for word in ("git stash", "reset", "checkout", " add ", "commit "):
            for line in code.splitlines():
                if not line.lstrip().startswith(("#", "echo")):
                    self.assertNotIn(word, line)


class StandalonePrePushTests(PushCase):
    """The project is the repo top, as in a clone of the GitHub repo."""

    proj_rel = ""

    def setUp(self):
        super().setUp()
        self.repo.base_commit()

    def test_push_runs_the_checks(self):
        rc, out = self.push("main")
        self.assertPasses(rc, out)
        self.assertIn("stub-check-ran", out)
        self.assertNotIn("is not inside", out)

    def test_failing_check_blocks_the_push(self):
        self.set_check(FAILING)
        self.repo.add("scripts/check-push.sh")
        self.repo.commit()
        rc, out = self.push("main")
        self.assertBlocked(
            rc, out, "test_x failed: boom", "blocked the push: suite"
        )
        self.assertNotIn("--no-verify", out)
        self.assertFalse(
            self.remote_has("main"), "the blocked push reached the remote"
        )

    def test_push_from_a_linked_worktree_runs_the_checks(self):
        tree = self.repo.top.parent / "linked"
        self.repo.git("worktree", "add", "-q", "-b", "wt", str(tree))
        r = subprocess.run(
            ["git", "push", "-q", "origin", "wt"],
            cwd=tree,
            env=self.repo.env,
            capture_output=True,
        )
        out = (r.stdout + r.stderr).decode()
        self.assertPasses(r.returncode, out)
        self.assertIn("stub-check-ran", out)
        self.assertNotIn("is not inside", out)

    def test_push_of_a_later_commit_runs_the_checks(self):
        self.assertPasses(*self.push("main"))
        self.repo.write("f.txt", "x\n")
        self.repo.add("f.txt")
        self.repo.commit()
        rc, out = self.push("main")
        self.assertPasses(rc, out)
        self.assertIn("stub-check-ran", out)


if __name__ == "__main__":
    unittest.main()
