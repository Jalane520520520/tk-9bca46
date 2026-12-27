"""The commit hook and CI run ruff format, ruff check, vulture and Semgrep's
no-in-place-writes rule with the same settings.

The hook's commands live in tools/precommit/package.json, CI's in
scripts/check-commit.sh. When one changes and the other does not, a commit can pass
the hook and fail CI, or the other way round (vulture stayed at --min-confidence 80
in the hook after CI changed it).
"""

import json
import re
import shlex
import unittest
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[3]
HOOK = PROJECT / "tools" / "precommit" / "package.json"
CI = PROJECT / "scripts" / "check-commit.sh"

# Only the hook needs these: it checks the staged files it is handed, and must skip
# the ones the tool's own config excludes.
HOOK_ONLY = {"{files}", "--force-exclude"}
# Each tool is told apart by its name and, for ruff, its subcommand.
TOOLS = (("ruff", "format"), ("ruff", "check"), ("vulture",), ("semgrep",))
# What CI scans where the hook scans the staged files ({files}).
CI_SCANS = {("semgrep",): "spm_report"}


def options(words, tool):
    """The words after the tool's name (and subcommand), minus file lists."""
    at = next(
        i
        for i in range(len(words))
        if tuple(Path(w).name for w in words[i : i + len(tool)]) == tool
    )
    return [w for w in words[at + len(tool) :] if w not in HOOK_ONLY]


def hook_command(tool):
    scripts = json.loads(HOOK.read_text("utf-8"))["scripts"]
    for command in scripts.values():
        words = shlex.split(command)
        try:
            return options(words, tool)
        except StopIteration:
            continue
    raise AssertionError(f"the hook never runs {' '.join(tool)}")


def ci_lines(text):
    """The script's lines, with a line ending in a backslash joined to the next, as bash reads them.

    Bash drops the backslash and the newline and adds no space: `80\\<newline>0` is `800`.
    """
    return text.replace("\\\n", "").splitlines()


def ci_command(tool, text):
    for line in ci_lines(text):
        if not line.startswith("run "):
            continue
        words = [
            re.sub(r'^"?\$\{B\}', "", w).strip('"')
            for w in shlex.split(line, comments=True)
        ]
        try:
            found = options(words, tool)
        except StopIteration:
            continue
        return [w for w in found if w != CI_SCANS.get(tool)]
    raise AssertionError(f"CI never runs {' '.join(tool)}")


class HookMatchesCi(unittest.TestCase):
    def test_ruff_vulture_and_semgrep_have_the_same_settings_in_the_hook_and_in_ci(
        self,
    ):
        for tool in TOOLS:
            with self.subTest(tool=" ".join(tool)):
                self.assertEqual(
                    hook_command(tool), ci_command(tool, CI.read_text("utf-8"))
                )

    def test_a_command_continued_on_the_next_line_is_read_whole(self):
        script = (
            'run "${B}semgrep" --config p/python --quiet \\\n'
            "    --exclude-rule some.rule spm_report\n"
            'run "${B}vulture" spm_report --min-confidence 80\n'
        )
        self.assertEqual(
            ci_command(("semgrep",), script),
            ["--config", "p/python", "--quiet", "--exclude-rule", "some.rule"],
        )
        self.assertEqual(
            ci_command(("vulture",), script),
            ["spm_report", "--min-confidence", "80"],
        )

    def test_a_continued_line_joins_with_no_space_like_bash(self):
        script = 'run "${B}vulture" --min-confidence 8\\\n0\n'
        self.assertEqual(
            ci_command(("vulture",), script), ["--min-confidence", "80"]
        )

    def test_a_comment_after_a_command_is_not_an_option(self):
        script = 'run "${B}vulture"  # paths and settings: pyproject.toml\n'
        self.assertEqual(ci_command(("vulture",), script), [])


if __name__ == "__main__":
    unittest.main()
