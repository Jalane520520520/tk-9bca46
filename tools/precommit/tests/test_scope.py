"""The hook looks only at the project folder and only at what is committed.

Galaxy holds thousands of staged files from other people, and other agents
commit there with `git commit -- <paths>`.
"""

import subprocess
import sys
import unittest

from support import BAD_JSON, BAD_MD, LIMIT_BYTES, PROJ_REL, HookCase, exact


class OthersWorkIsNotChecked(HookCase):
    def stage_other_peoples_work(self, count=120):
        """Many staged files outside and inside the project that would block."""
        for i in range(count):
            self.repo.write(
                f"Project/other/big_{i}.py",
                exact(LIMIT_BYTES * 2),
                project=False,
            )
            self.repo.write(
                f"Project/other/bad_{i}.json", BAD_JSON, project=False
            )
        self.repo.git("add", "-A", "Project/other")
        self.repo.write("theirs_big.py", exact(LIMIT_BYTES * 2))
        self.repo.write("theirs_bad.json", BAD_JSON)
        self.repo.add("theirs_big.py", "theirs_bad.json")

    def test_commit_of_one_small_project_file_ignores_all_of_it(self):
        self.stage_other_peoples_work()
        self.repo.write("mine.py", "x = 1\n")
        self.repo.git("add", "-N", "--", f"{PROJ_REL}/mine.py")
        self.assertPasses(*self.repo.commit("mine.py"))
        names = self.repo.git("show", "--name-only", "-z", "--format=").stdout
        self.assertEqual(
            names.decode().split("\0")[:-1], [f"{PROJ_REL}/mine.py"]
        )

    def test_other_peoples_staged_files_stay_staged_after_my_commit(self):
        self.stage_other_peoples_work(count=5)
        before = self.repo.git("diff", "--cached", "--raw").stdout
        self.repo.write("mine.py", "x = 1\n")
        self.repo.git("add", "-N", "--", f"{PROJ_REL}/mine.py")
        self.assertPasses(*self.repo.commit("mine.py"))
        after = self.repo.git("diff", "--cached", "--raw").stdout
        self.assertEqual(before, after)

    def test_commit_outside_the_project_is_untouched_even_if_project_is_dirty(
        self,
    ):
        self.stage_other_peoples_work(count=3)
        self.repo.write("Project/other/mine.md", BAD_MD, project=False)
        self.repo.git("add", "-N", "--", "Project/other/mine.md")
        rc, out = self.repo.commit("Project/other/mine.md", project=False)
        self.assertPasses(rc, out)
        self.assertEqual(out.strip(), "")

    def test_my_big_file_is_blocked_even_among_many_others(self):
        self.stage_other_peoples_work(count=3)
        self.repo.write("mine_big.py", exact(LIMIT_BYTES + 1))
        self.repo.git("add", "-N", "--", f"{PROJ_REL}/mine_big.py")
        rc, out = self.repo.commit("mine_big.py")
        self.assertBlocked(rc, out, f"{PROJ_REL}/mine_big.py")
        self.assertNotIn("theirs_big.py", out)
        self.assertNotIn("big_0.py", out)

    def test_my_badly_formatted_file_is_blocked_among_many_others(self):
        self.stage_other_peoples_work(count=3)
        self.repo.write("mine.json", BAD_JSON)
        self.repo.git("add", "-N", "--", f"{PROJ_REL}/mine.json")
        rc, out = self.repo.commit("mine.json")
        self.assertBlocked(rc, out, f"{PROJ_REL}/mine.json")
        self.assertNotIn("theirs_bad.json", out)

    def test_a_blocked_commit_leaves_the_history_and_index_as_they_were(self):
        self.stage_other_peoples_work(count=3)
        self.repo.base_commit()
        head = self.repo.head()
        self.repo.write("mine_big.py", exact(LIMIT_BYTES + 1))
        self.repo.git("add", "-N", "--", f"{PROJ_REL}/mine_big.py")
        index_before = self.repo.git("ls-files", "-s").stdout
        rc, _ = self.repo.commit("mine_big.py")
        self.assertNotEqual(rc, 0)
        self.assertEqual(self.repo.head(), head)
        self.assertEqual(self.repo.git("ls-files", "-s").stdout, index_before)

    def test_the_audit_flag_lists_only_project_files(self):
        self.repo.write(
            "Project/other/big.py", exact(LIMIT_BYTES * 2), project=False
        )
        self.repo.write("mine_big.py", exact(LIMIT_BYTES + 1))
        self.repo.git("add", "-A")
        script = self.repo.proj / "tools" / "precommit" / "check_size.py"
        r = subprocess.run(
            [sys.executable, str(script), "--tracked", "--list"],
            cwd="/",
            capture_output=True,
            env=self.repo.env,
            check=False,
        )
        lines = r.stdout.decode().splitlines()
        self.assertEqual(r.returncode, 1, r.stderr + r.stdout)
        self.assertEqual(len(lines), 1, (lines, r.stderr))
        self.assertIn(f"{PROJ_REL}/mine_big.py", lines[0])


class LinkedWorktree(HookCase):
    """Agents commit from `git worktree add` copies; git hands the hook GIT_DIR there."""

    def commit_in_worktree(self, name, content):
        self.repo.base_commit()
        wt = self.repo.top.parent / "wt"
        self.repo.git("worktree", "add", "-q", "-b", "wt", str(wt))
        (wt / PROJ_REL / name).write_text(content)
        rel = f"{PROJ_REL}/{name}"
        for args in (
            ("add", "-N", "--", rel),
            ("commit", "-q", "-m", "t", "--", rel),
        ):
            r = subprocess.run(
                ["git", *args], cwd=wt, env=self.repo.env, capture_output=True
            )
        return r.returncode, (r.stdout + r.stderr).decode()

    def test_a_small_file_commits_from_a_worktree(self):
        rc, out = self.commit_in_worktree("mine.py", "x = 1\n")
        self.assertNotIn("Traceback", out)
        self.assertPasses(rc, out)

    def test_a_big_file_is_still_blocked_in_a_worktree(self):
        rc, out = self.commit_in_worktree("mine_big.py", exact(LIMIT_BYTES + 1))
        self.assertNotIn("Traceback", out)
        self.assertBlocked(rc, out, f"{PROJ_REL}/mine_big.py")


class ProjectIsTheRepoTop(HookCase):
    """In the GitHub repo the project folder is the repo top; CI runs the same hook."""

    proj_rel = ""

    def test_a_small_file_commits_and_is_counted(self):
        self.repo.base_commit()
        self.repo.write("mine.py", "x = 1\n")
        self.repo.git("add", "-N", "--", "mine.py")
        rc, out = self.repo.commit("mine.py")
        self.assertPasses(rc, out)
        self.assertIn("1 staged file(s) in .", out)

    def test_a_big_file_is_blocked(self):
        self.repo.base_commit()
        self.repo.write("mine_big.py", exact(LIMIT_BYTES + 1))
        self.repo.git("add", "-N", "--", "mine_big.py")
        self.assertBlocked(*self.repo.commit("mine_big.py"), "mine_big.py")

    def test_bad_json_is_blocked_by_prettier(self):
        self.repo.base_commit()
        self.repo.write("bad.json", BAD_JSON)
        self.repo.git("add", "-N", "--", "bad.json")
        self.assertBlocked(*self.repo.commit("bad.json"), "bad.json")


if __name__ == "__main__":
    unittest.main()
