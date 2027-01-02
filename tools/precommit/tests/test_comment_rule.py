import json
import subprocess
import tempfile
import unittest
from pathlib import Path

from support import PRECOMMIT, PROJECT, run, semgrep_on

RULES = PROJECT / "semgrep-mechanical.yml"
RULE = "new-comment-line"
SLASH_RULE = "new-slash-comment-line"


def reported_lines(source, name, rule=RULE):
    exit_code, output = semgrep_on(source, name, RULES, "--json")
    lines = sorted(
        finding["start"]["line"]
        for finding in json.loads(output)["results"]
        if finding["check_id"].endswith(rule)
    )
    if exit_code not in (0, 1):
        raise AssertionError(output)
    return lines


class CommentLines(unittest.TestCase):
    def test_a_trailing_comment_on_code_is_reported(self):
        source = "LIMIT = 5  \x23 wrong passwords in a row\n"
        self.assertEqual(
            reported_lines(source, "spm_report/login_guard.py"), [1]
        )

    def test_a_comment_on_its_own_line_is_reported_in_every_scanned_folder(
        self,
    ):
        for name in (
            "spm_report/sources/sql.py",
            "tests/test_x.py",
            "tools/ship_mac.py",
            "tools/precommit/tests/test_x.py",
            "scripts/check_sizes.py",
        ):
            with self.subTest(name):
                self.assertEqual(
                    reported_lines("x = 1\n  \x23 why x is 1\n", name), [2]
                )

    def test_a_comment_in_a_shell_script_or_workflow_is_reported(self):
        self.assertEqual(
            reported_lines(
                "#!/usr/bin/env bash\n# say hi\necho hi\n", "scripts/a.sh"
            ),
            [2],
        )
        self.assertEqual(
            reported_lines(
                "on: push\n# run on push\n", ".github/workflows/checks.yml"
            ),
            [2],
        )

    def test_an_explanation_after_a_pragma_is_reported(self):
        source = "import os  \x23 noqa: E402  (the path is set above)\n"
        self.assertEqual(reported_lines(source, "spm_report/auth.py"), [1])

    def test_tool_pragmas_are_clean(self):
        source = (
            "import os  \x23 noqa: E402\n"
            "x = os.sep  \x23 noqa\n"
            "y = x.foo  \x23 type: ignore[attr-defined]\n"
            "z = x.bar  \x23 pyright: ignore[reportAttributeAccessIssue]\n"
            "if x:  \x23 pragma: no cover\n"
            "    pass\n"
            "open(x)  \x23 nosemgrep\n"
            "# fmt: off\n"
            "# fmt: on\n"
        )
        self.assertEqual(reported_lines(source, "spm_report/auth.py"), [])

    def test_a_line_that_holds_only_an_issue_link_is_clean(self):
        source = "# https://github.com/owner/repo/issues/144\nx = 1\n"
        self.assertEqual(reported_lines(source, "spm_report/auth.py"), [])

    def test_a_shebang_a_colour_and_a_shell_argument_count_are_clean(self):
        self.assertEqual(
            reported_lines(
                '#!/usr/bin/env python3\nCSS = "a { color: #c00 }"\n',
                "spm_report/web_css.py",
            ),
            [],
        )
        self.assertEqual(
            reported_lines(
                '#!/usr/bin/env bash\necho "$#" "${#x}"\n', "scripts/a.sh"
            ),
            [],
        )

    def test_a_hash_inside_a_string_is_clean(self):
        source = (
            'write(tmp, "import os  \x23 noqa: F401\\n")\n'
            "assertReported('p.write_text(x)  \x23 nosemgrep\\n')\n"
            'code = "x = 1  \x23 point BT-12-02\\n"\n'
            'say("it\'s  \x23 1")\n'
        )
        self.assertEqual(reported_lines(source, "tests/test_x.py"), [])

    def test_a_comment_after_a_string_is_reported(self):
        source = (
            'NAME = "a \\" b"  \x23 why\n'
            "SHEET = 'x'  \x23 why\n"
            "echo \"$#\" 'it' \x23 why\n"
        )
        self.assertEqual(reported_lines(source, "tests/test_x.py"), [1, 2, 3])

    def test_a_slash_comment_in_sandcastle_or_a_local_script_is_reported(self):
        for name in (
            ".sandcastle/agent-workflows/shared/common.ts",
            "scripts/grok-local.mjs",
        ):
            with self.subTest(name):
                self.assertEqual(
                    reported_lines(
                        'const model = "grok-4.7-xhigh";\n// the next agent narration\n',
                        name,
                        SLASH_RULE,
                    ),
                    [2],
                )

    def test_a_block_comment_in_sandcastle_is_reported(self):
        self.assertEqual(
            reported_lines(
                'const model = "grok-4.7-xhigh";\n/* narration */\n',
                ".sandcastle/agent-workflows/shared/common.ts",
                SLASH_RULE,
            ),
            [2],
        )

    def test_a_regex_literal_that_holds_slashes_is_clean(self):
        source = "assert.doesNotMatch(source, /^\\s*\\/\\//m);\n"
        self.assertEqual(
            reported_lines(source, "scripts/grok-local.test.mjs", SLASH_RULE),
            [],
        )

    def test_a_url_and_prettier_ignore_in_typescript_are_clean(self):
        source = (
            'const url = "https://github.com/owner/repo";\n'
            "// prettier-ignore\n"
            "const kept = 1;\n"
        )
        self.assertEqual(
            reported_lines(
                source,
                ".sandcastle/agent-workflows/shared/common.ts",
                SLASH_RULE,
            ),
            [],
        )

    def test_copied_files_and_fixtures_are_not_scanned(self):
        for name in (
            ".github/workflows/agent-implement.yml",
            "tools/precommit/tests/fixtures/old.py",
            "ci/app/spm_report/auth.py",
        ):
            with self.subTest(name):
                self.assertEqual(reported_lines("# copied\nx = 1\n", name), [])


class TheHookBlocksOnlyNewCommentLines(unittest.TestCase):
    OLD = "LIMIT = 5  \x23 an old comment waits until someone edits its line\n"

    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.repo = Path(scratch.name)
        for name in ("semgrep-mechanical.yml", ".semgrepignore"):
            (self.repo / name).write_bytes((PROJECT / name).read_bytes())
        self.write(self.OLD)
        self.git("init", "-q", "-b", "main")
        self.git("add", "-A")
        self.git(
            "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "base"
        )

    def write(self, text):
        path = self.repo / "spm_report" / "login_guard.py"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    def git(self, *args):
        subprocess.run(
            ["git", *args], cwd=self.repo, check=True, capture_output=True
        )

    def hook(self):
        self.git("add", "-A")
        commands, globs = run.load_config(PRECOMMIT / "package.json")
        todo = {
            key: command
            for key, command, _ in run.plan(
                commands, globs, ["spm_report/login_guard.py"]
            )
        }
        command = todo["check:mechanical"].replace(
            "tools/precommit/check_mechanical.py",
            str(PRECOMMIT / "check_mechanical.py"),
        )
        result = subprocess.run(
            ["sh", "-c", command],
            cwd=self.repo,
            env=run.tool_env(),
            capture_output=True,
            text=True,
            check=False,
        )
        return result.returncode, result.stdout + result.stderr

    def test_a_new_comment_line_is_rejected(self):
        self.write(self.OLD + "# the next agent's narration\nx = 1\n")
        exit_code, output = self.hook()
        self.assertEqual(exit_code, 1, output)
        self.assertIn(RULE, output)

    def test_a_new_noqa_line_and_the_old_comment_pass(self):
        self.write(self.OLD + "import os  \x23 noqa: E402\n")
        exit_code, output = self.hook()
        self.assertEqual(exit_code, 0, output)

    def test_a_new_slash_comment_in_common_ts_is_rejected(self):
        path = (
            self.repo
            / ".sandcastle"
            / "agent-workflows"
            / "shared"
            / "common.ts"
        )
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            'export const model = "grok-4.7-xhigh";\n', encoding="utf-8"
        )
        self.git("add", "-A")
        self.git(
            "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "ts"
        )
        path.write_text(
            'export const model = "grok-4.7-xhigh";\n// narration\n',
            encoding="utf-8",
        )
        self.git("add", "-A")
        commands, globs = run.load_config(PRECOMMIT / "package.json")
        todo = {
            key: command
            for key, command, _ in run.plan(
                commands,
                globs,
                [".sandcastle/agent-workflows/shared/common.ts"],
            )
        }
        command = todo["check:mechanical"].replace(
            "tools/precommit/check_mechanical.py",
            str(PRECOMMIT / "check_mechanical.py"),
        )
        result = subprocess.run(
            ["sh", "-c", command],
            cwd=self.repo,
            env=run.tool_env(),
            capture_output=True,
            text=True,
            check=False,
        )
        output = result.stdout + result.stderr
        self.assertEqual(result.returncode, 1, output)
        self.assertIn(SLASH_RULE, output)


if __name__ == "__main__":
    unittest.main()
