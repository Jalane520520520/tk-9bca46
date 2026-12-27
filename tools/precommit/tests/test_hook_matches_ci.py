import json
import re
import shlex
import unittest
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[3]
HOOK = PROJECT / "tools" / "precommit" / "package.json"
CI = PROJECT / "scripts" / "check-commit.sh"

HOOK_ONLY = {"{files}", "--force-exclude"}
TOOLS = (("ruff", "format"), ("ruff", "check"), ("vulture",), ("semgrep",))
CI_SCANS = {("semgrep",): "spm_report"}


def options(words, tool):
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
                self.assertEqual(hook_command(tool), ci_command(tool))


if __name__ == "__main__":
    unittest.main()
