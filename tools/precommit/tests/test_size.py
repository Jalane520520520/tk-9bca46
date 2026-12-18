import os
import unittest

from support import (
    BAD_JSON,
    BAD_MD,
    GOOD_JSON,
    LIMIT_BYTES,
    PROJ_REL,
    HookCase,
    exact,
    sized_python,
)


class SizeLimitTests(HookCase):
    def test_exactly_at_limit_passes(self):
        self.repo.write("a.py", exact(LIMIT_BYTES))
        self.repo.add("a.py")
        self.assertPasses(*self.repo.commit())

    def test_one_byte_over_blocks_and_says_numbers(self):
        self.repo.write("a.py", exact(LIMIT_BYTES + 1))
        self.repo.add("a.py")
        rc, out = self.repo.commit()
        self.assertBlocked(
            rc, out, f"{PROJ_REL}/a.py", "5,001", "5,000", "20,001 bytes"
        )

    def test_message_forbids_dodges(self):
        self.repo.write("a.py", exact(LIMIT_BYTES + 1))
        self.repo.add("a.py")
        rc, out = self.repo.commit()
        self.assertBlocked(rc, out, "--no-verify", "minif", "comments")

    def test_blocked_commit_creates_no_commit(self):
        self.repo.write("ok.py", "x = 1\n")
        self.repo.add("ok.py")
        self.repo.commit()
        before = self.repo.head()
        self.repo.write("a.py", exact(LIMIT_BYTES + 1))
        self.repo.add("a.py")
        rc, _ = self.repo.commit()
        self.assertNotEqual(rc, 0)
        self.assertEqual(before, self.repo.head())

    def test_first_commit_on_unborn_branch_is_checked(self):
        self.repo.write("a.py", exact(LIMIT_BYTES + 1))
        self.repo.add("a.py")
        self.assertEqual(self.repo.head(), "")
        rc, out = self.repo.commit()
        self.assertBlocked(rc, out, f"{PROJ_REL}/a.py")


class StagedVersusWorkingTree(HookCase):
    def test_staged_small_working_tree_big_passes(self):
        self.repo.write("a.py", "x = 1\n")
        self.repo.add("a.py")
        self.repo.write("a.py", exact(LIMIT_BYTES * 3))
        self.assertPasses(*self.repo.commit())

    def test_staged_big_working_tree_small_blocks(self):
        self.repo.write("a.py", exact(LIMIT_BYTES + 100))
        self.repo.add("a.py")
        self.repo.write("a.py", "x = 1\n")
        rc, out = self.repo.commit()
        self.assertBlocked(rc, out, f"{PROJ_REL}/a.py")

    def test_prettier_staged_bad_working_tree_good_blocks(self):
        self.repo.write("a.json", BAD_JSON)
        self.repo.add("a.json")
        self.repo.write("a.json", GOOD_JSON)
        rc, out = self.repo.commit()
        self.assertBlocked(rc, out, f"{PROJ_REL}/a.json", "prettier")

    def test_prettier_staged_good_working_tree_bad_passes(self):
        self.repo.write("a.json", GOOD_JSON)
        self.repo.add("a.json")
        self.repo.write("a.json", BAD_JSON)
        self.assertPasses(*self.repo.commit())


class FileKinds(HookCase):
    def test_deleted_big_file_passes(self):
        self.repo.write("a.py", exact(LIMIT_BYTES * 2))
        self.repo.write("keep.py", "x = 1\n")
        self.repo.base_commit()
        self.repo.git("rm", "-q", "--", f"{PROJ_REL}/a.py")
        self.assertPasses(*self.repo.commit())

    def test_deleted_badly_formatted_json_passes(self):
        self.repo.write("a.json", BAD_JSON)
        self.repo.base_commit()
        self.repo.git("rm", "-q", "--", f"{PROJ_REL}/a.json")
        self.assertPasses(*self.repo.commit())

    def test_rename_of_small_file_passes(self):
        self.repo.write("a.py", "x = 1\n")
        self.repo.base_commit()
        self.repo.git("mv", f"{PROJ_REL}/a.py", f"{PROJ_REL}/b.py")
        self.assertPasses(*self.repo.commit())

    def test_rename_of_big_file_is_checked_under_the_new_name(self):
        self.repo.write("a.py", exact(LIMIT_BYTES + 400))
        self.repo.base_commit()
        self.repo.git("mv", f"{PROJ_REL}/a.py", f"{PROJ_REL}/b.py")
        rc, out = self.repo.commit()
        self.assertBlocked(rc, out, f"{PROJ_REL}/b.py")
        self.assertNotIn(f"{PROJ_REL}/a.py", out)

    def test_rename_with_edit_that_shrinks_file_passes(self):
        self.repo.write("a.py", exact(LIMIT_BYTES + 400))
        self.repo.base_commit()
        self.repo.git("mv", f"{PROJ_REL}/a.py", f"{PROJ_REL}/b.py")
        self.repo.write("b.py", exact(LIMIT_BYTES))
        self.repo.add("b.py")
        self.assertPasses(*self.repo.commit())

    def test_big_binary_file_passes(self):
        self.repo.write("a.dll", b"MZ\x00\x01" * (LIMIT_BYTES))
        self.repo.add("a.dll")
        self.assertPasses(*self.repo.commit())

    def test_binary_after_text_header_still_binary(self):
        self.repo.write("a.dat", b"header text\n" + b"\x00" * (LIMIT_BYTES * 2))
        self.repo.add("a.dat")
        self.assertPasses(*self.repo.commit())

    def test_lock_files_are_skipped(self):
        self.repo.write("uv.lock", exact(LIMIT_BYTES * 5, "# "))
        self.repo.write(
            "tools/x/package-lock.json",
            '{"a": "' + "x" * LIMIT_BYTES * 5 + '"}\n',
        )
        self.repo.add("uv.lock", "tools/x/package-lock.json")
        self.assertPasses(*self.repo.commit())

    def test_symlink_is_not_measured(self):
        os.symlink("t" * 300, self.repo.proj / "link")
        self.repo.add("link")
        self.assertPasses(*self.repo.commit())


class Names(HookCase):
    def test_chinese_and_space_names_blocked_and_printed_readably(self):
        for name in ("需求 清单 总表.py", "my file.txt", "回复记录/长文件.md"):
            self.repo.write(name, exact(LIMIT_BYTES + 8, "# "))
            self.repo.add(name)
        rc, out = self.repo.commit()
        self.assertBlocked(
            rc,
            out,
            f"{PROJ_REL}/需求 清单 总表.py",
            f"{PROJ_REL}/my file.txt",
            f"{PROJ_REL}/回复记录/长文件.md",
        )
        self.assertNotIn("\\346", out)

    def test_chinese_named_json_is_prettier_checked(self):
        self.repo.write("收款 记录.json", BAD_JSON)
        self.repo.add("收款 记录.json")
        rc, out = self.repo.commit()
        self.assertBlocked(rc, out, f"{PROJ_REL}/收款 记录.json")
        self.assertIn("'收款 记录.json'", out)


class PartialCommits(HookCase):
    def test_commit_with_path_ignores_other_staged_files(self):
        self.repo.write("big.py", exact(LIMIT_BYTES * 2))
        self.repo.write("bad.json", BAD_JSON)
        self.repo.write("small.py", "x = 1\n")
        self.repo.add("big.py", "bad.json", "small.py")
        self.assertPasses(*self.repo.commit("small.py"))
        staged = self.repo.git(
            "diff", "--cached", "--name-only"
        ).stdout.decode()
        self.assertIn("big.py", staged)

    def test_commit_with_path_checks_the_named_big_file(self):
        self.repo.write("big.py", exact(LIMIT_BYTES * 2))
        self.repo.write("other_big.py", exact(LIMIT_BYTES * 2))
        self.repo.write("small.py", "x = 1\n")
        self.repo.add("other_big.py", "small.py")
        self.repo.git("add", "-N", "--", f"{PROJ_REL}/big.py")
        rc, out = self.repo.commit("big.py")
        self.assertBlocked(rc, out, f"{PROJ_REL}/big.py")
        self.assertNotIn("other_big.py", out)

    def test_commit_with_path_uses_working_tree_content_of_that_path(self):
        self.repo.write("a.json", GOOD_JSON)
        self.repo.base_commit()
        self.repo.write("a.json", BAD_JSON)
        rc, out = self.repo.commit("a.json")
        self.assertBlocked(rc, out, f"{PROJ_REL}/a.json")

    def test_commit_with_path_does_not_change_other_staged_files(self):
        self.repo.write("a.json", GOOD_JSON)
        self.repo.write("staged_only.py", "y = 2\n")
        self.repo.add("a.json", "staged_only.py")
        before = self.repo.git("diff", "--cached", "--raw").stdout
        self.repo.write("c.py", "z = 3\n")
        self.repo.git("add", "-N", "--", f"{PROJ_REL}/c.py")
        self.assertPasses(*self.repo.commit("c.py"))
        after = self.repo.git("diff", "--cached", "--raw").stdout
        self.assertIn(b"staged_only.py", after)
        self.assertIn(b"a.json", after)
        self.assertNotEqual(before, b"")


class OutsideProject(HookCase):
    def test_files_outside_project_are_ignored(self):
        self.repo.write(
            "Project/other/big.py", exact(LIMIT_BYTES * 3), project=False
        )
        self.repo.write("Project/other/bad.json", BAD_JSON, project=False)
        self.repo.write("Project/other/bad.md", BAD_MD, project=False)
        self.repo.write("README.md", BAD_MD, project=False)
        self.repo.add(
            "Project/other/big.py",
            "Project/other/bad.json",
            "Project/other/bad.md",
            "README.md",
            project=False,
        )
        self.assertPasses(*self.repo.commit(project=False))

    def test_sibling_folder_with_same_prefix_is_ignored(self):
        sibling = PROJ_REL + "_copy/big.py"
        self.repo.write(sibling, exact(LIMIT_BYTES * 3), project=False)
        self.repo.add(sibling, project=False)
        self.assertPasses(*self.repo.commit(project=False))


class SyntaxErrorPython(HookCase):
    def test_python_syntax_error_still_gets_size_message(self):
        text = "def broken(:\n    pass\n\n" + sized_python(60, 400)
        self.assertGreater(len(text.encode()), LIMIT_BYTES)
        self.repo.write("bad.py", text)
        self.repo.add("bad.py")
        rc, out = self.repo.commit()
        self.assertBlocked(
            rc, out, f"{PROJ_REL}/bad.py", "syntax error", "handler_"
        )
        self.assertNotIn("Traceback", out)


if __name__ == "__main__":
    unittest.main()
