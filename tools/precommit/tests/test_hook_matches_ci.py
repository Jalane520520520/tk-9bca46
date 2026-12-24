"""The commit hook and CI run each shared tool with the same settings.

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
TOOLS = (("ruff", "format"), ("ruff", "check"), ("vulture",))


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


def ci_command(tool):
    for line in CI.read_text("utf-8").splitlines():
        if not line.startswith("run "):
            continue
        words = [
            re.sub(r'^"?\$\{B\}', "", w).strip('"') for w in shlex.split(line)
        ]
        try:
            return options(words, tool)
        except StopIteration:
            continue
    raise AssertionError(f"CI never runs {' '.join(tool)}")


class HookMatchesCi(unittest.TestCase):
    def test_each_shared_tool_has_the_same_settings_in_the_hook_and_in_ci(self):
        for tool in TOOLS:
            with self.subTest(tool=" ".join(tool)):
                self.assertEqual(hook_command(tool), ci_command(tool))


if __name__ == "__main__":
    unittest.main()
