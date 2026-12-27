"""The new-comment rule of semgrep-mechanical.yml: a change adds no comment line.

Run: python3 -m unittest discover -s tools/precommit/tests -p "test_comment_rule.py"
"""

import unittest

from support import PROJECT, semgrep_on
from test_mechanical_rules import ScratchRepo

RULES = PROJECT / "semgrep-mechanical.yml"
RULE = "new-comment-line"
HASH = "#"


def is_reported(source, name):
    exit_code, output = semgrep_on(source, name, RULES)
    reported = RULE in output
    if exit_code != (1 if reported else 0):
        raise AssertionError(f"exit code {exit_code}:\n{output}")
    return reported


class NewComments(unittest.TestCase):
    def test_a_comment_line_in_code_is_reported(self):
        for name, source in (
            (
                "spm_report/login_guard.py",
                f"{HASH} wrong passwords\nLIMIT = 5\n",
            ),
            (
                "spm_report/login_guard.py",
                f"LIMIT = 5  {HASH} wrong passwords\n",
            ),
            (
                "tests/test_x.py",
                f"def test_x():\n    {HASH} narration\n    pass\n",
            ),
            ("tools/ship_to_server.py", f"{HASH} copy the build\nx = 1\n"),
            ("scripts/check_sizes.py", f"x = 1  {HASH}{HASH} banner\n"),
            ("scripts/run-suite.sh", f"#!/bin/sh\n{HASH} the suite\nexit 0\n"),
            ("semgrep-rules.yml", f"rules: []  {HASH} none yet\n"),
            ("tools/windows/db.yml", f"{HASH} the job\non: push\n"),
            ("ci/.github/workflows/lic16.yml", f"{HASH} the job\non: push\n"),
        ):
            with self.subTest(name=name, source=source):
                self.assertTrue(is_reported(source, name))

    def test_tool_pragmas_are_clean(self):
        for pragma in (
            "noqa: E402",
            "noqa",
            "type: ignore[attr-defined]",
            "pyright: ignore[reportPrivateUsage]",
            "pragma: no cover",
            "nosemgrep",
            "fmt: off",
            "fmt: on",
        ):
            source = f"import x  {HASH} {pragma}\n"
            with self.subTest(pragma):
                self.assertFalse(is_reported(source, "spm_report/auth.py"))

    def test_words_before_a_pragma_or_a_pragma_word_in_prose_are_reported(
        self,
    ):
        for comment in (
            f"the long reason we did this {HASH} noqa",
            "pragma once I thought",
            "noqa-ish words here",
        ):
            source = f"x = 1  {HASH} {comment}\n"
            with self.subTest(comment):
                self.assertTrue(is_reported(source, "spm_report/auth.py"))

    def test_a_line_holding_only_an_issue_link_is_clean(self):
        link = "https://github.com/owner/repo/issues/144"
        source = f"def f():\n    {HASH} {link}\n    return 1\n"
        self.assertFalse(is_reported(source, "spm_report/auth.py"))

    def test_a_line_holding_only_a_link_that_is_not_an_issue_is_reported(
        self,
    ):
        for link in (
            "https://example.com/anything",
            "https://github.com/owner/repo/pull/5",
        ):
            source = f"{HASH} {link}\nx = 1\n"
            with self.subTest(link):
                self.assertTrue(is_reported(source, "spm_report/auth.py"))

    def test_an_issue_link_after_words_is_reported(self):
        link = "https://github.com/owner/repo/issues/144"
        source = f"{HASH} see {link}\nx = 1\n"
        self.assertTrue(is_reported(source, "spm_report/auth.py"))

    def test_a_shebang_and_a_hash_inside_a_string_are_clean(self):
        self.assertFalse(
            is_reported("#!/usr/bin/env bash\nexit 0\n", "scripts/x.sh")
        )
        self.assertFalse(
            is_reported('RED = "#ff0000"\n', "spm_report/render_layout.py")
        )

    def test_a_css_id_or_colour_after_a_space_in_a_string_is_clean(self):
        source = (
            'CSS = """\n#damaged{color:red}\na{border:1px solid #bb2227}\n"""\n'
        )
        self.assertFalse(is_reported(source, "spm_report/web_css.py"))

    def test_copied_files_are_not_scanned(self):
        source = f"{HASH} narration\nx = 1\n"
        for name in (
            "ci/app/auth.py",
            ".claude/agents/x.py",
            ".agents/skills/x.py",
            ".sandcastle/x.sh",
            ".github/workflows/agent-implement.yml",
            "report.ini",
        ):
            with self.subTest(name):
                self.assertFalse(is_reported(source, name))


class OnlyNewCommentsBlock(ScratchRepo):
    def setUp(self):
        super().setUp()
        self.commit("base")

    def test_a_new_comment_is_blocked_beside_old_ones(self):
        self.write(
            "spm_report/auth.py",
            self.repo.joinpath("spm_report/auth.py").read_text("utf-8")
            + f"\n\n{HASH} narration\nX = 1\n",
        )
        exit_code, output = self.hook("spm_report/auth.py")
        self.assertEqual(exit_code, 1, output)
        self.assertIn(RULE, output)

    def test_a_new_noqa_line_passes(self):
        self.write(
            "spm_report/auth.py",
            self.repo.joinpath("spm_report/auth.py").read_text("utf-8")
            + f"\n\nimport os  {HASH} noqa: E402\n",
        )
        exit_code, output = self.hook("spm_report/auth.py")
        self.assertEqual(exit_code, 0, output)


if __name__ == "__main__":
    unittest.main()
