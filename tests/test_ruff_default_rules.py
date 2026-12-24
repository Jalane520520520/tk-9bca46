"""Ticket 56: the project's Ruff check keeps Ruff's own default rule set.

Ruff's `select` replaces the default set, so pyproject.toml has none: the
project's rules go in `extend-select`. The pyproject checks read the file
itself, so the Windows job (which has no checking tools) runs them too; the
checks against the pinned Ruff run everywhere but Windows
(scripts/check-commit.sh), and fail where Ruff is missing.
"""

import os
import pathlib
import re
import shutil
import subprocess
import sys
import tomllib
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
PINNED_RUFF = "0.17.7"
DEFAULT_RULES_FILE = (
    ROOT / "tests" / "fixtures" / f"ruff_{PINNED_RUFF}_default_rules.txt"
)
RULE_CODE = re.compile(r"\(([A-Z]+[0-9]+)\),?$")
# Default rules turned off on purpose, by name: (files, code) -> reason in pyproject.toml.
# Written here as well as there, so turning off one more rule takes two edits.
TURNED_OFF_ON_PURPOSE = {
    ("tools/precommit/**", code)
    for code in (
        "EXE002",
        "FURB167",
        "ISC004",
        "PLC0414",
        "PLW1510",
        "PT028",
        "RUF059",
        "RUF100",
    )
}


def default_rules() -> set[str]:
    lines = DEFAULT_RULES_FILE.read_text("utf-8").splitlines()
    return {line for line in lines if line and not line.startswith("#")}


def lint_config() -> dict:
    config = tomllib.loads((ROOT / "pyproject.toml").read_text("utf-8"))
    return config["tool"]["ruff"]["lint"]


def turned_off_selectors(lint: dict) -> set[tuple[str, str]]:
    """(files, selector) for every rule switched off; files "*" is everywhere."""
    everywhere = (*lint.get("ignore", ()), *lint.get("extend-ignore", ()))
    selectors = {("*", selector) for selector in everywhere}
    for key in ("per-file-ignores", "extend-per-file-ignores"):
        for files, codes in lint.get(key, {}).items():
            selectors |= {(files, code) for code in codes}
    return selectors


def rules_matched_by(selector: str, rules: set[str]) -> set[str]:
    if selector == "ALL":
        return set(rules)
    return {rule for rule in rules if rule.startswith(selector)}


def ruff_executable() -> str:
    tools_bin = os.environ.get("TOOLS_BIN")
    found = shutil.which("ruff", path=tools_bin or None)
    if found is None:
        raise FileNotFoundError(
            "ruff is not in TOOLS_BIN or on PATH (requirements-check.txt)"
        )
    return found


def enabled_rules(ruff: str, *options: str) -> set[str]:
    """The codes Ruff lists under linter.rules.enabled for a project file."""
    result = subprocess.run(
        [ruff, "check", *options, "--show-settings", "spm_report/__init__.py"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=True,
    )
    block = result.stdout.split("linter.rules.enabled = [", 1)[1].split(
        "\n]", 1
    )[0]
    return {
        m.group(1)
        for line in block.splitlines()
        if (m := RULE_CODE.search(line.strip()))
    }


class PyprojectKeepsTheDefaults(unittest.TestCase):
    def test_the_list_has_every_default_rule_of_ruff_0_17_7(self):
        self.assertEqual(len(default_rules()), 407)

    def test_no_select_replaces_the_default_set(self):
        self.assertNotIn("select", lint_config())

    def test_the_project_rules_are_added_with_extend_select(self):
        self.assertIn("extend-select", lint_config())

    def test_no_default_rule_is_turned_off(self):
        lint = lint_config()
        off = {
            (files, rule)
            for files, selector in turned_off_selectors(lint)
            for rule in rules_matched_by(selector, default_rules())
        }
        self.assertEqual(sorted(off - TURNED_OFF_ON_PURPOSE), [])

    def test_every_rule_turned_off_on_purpose_is_still_off(self):
        self.assertLessEqual(
            TURNED_OFF_ON_PURPOSE, turned_off_selectors(lint_config())
        )

    def test_no_other_ruff_config_replaces_pyproject(self):
        # A ruff.toml in any folder replaces pyproject.toml for the files under it.
        tracked = subprocess.run(
            ["git", "ls-files", "*ruff.toml"],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=True,
        ).stdout.split()
        self.assertEqual(tracked, [])

    def test_a_prefix_turns_off_every_rule_under_it(self):
        self.assertEqual(
            rules_matched_by("E4", {"E401", "E501", "F401"}), {"E401"}
        )
        self.assertEqual(
            rules_matched_by("ALL", {"E401", "F401"}), {"E401", "F401"}
        )


@unittest.skipIf(
    sys.platform == "win32",
    "Windows 任务没有检查工具：Linux 上的 scripts/check-commit.sh 跑这些",
)
class PinnedRuffKeepsTheDefaults(unittest.TestCase):
    def test_the_installed_ruff_is_the_pinned_one(self):
        result = subprocess.run(
            [ruff_executable(), "--version"],
            capture_output=True,
            text=True,
            check=True,
        )
        self.assertEqual(result.stdout.split(), ["ruff", PINNED_RUFF])
        self.assertIn(
            f"ruff=={PINNED_RUFF}",
            (ROOT / "requirements-check.txt").read_text("utf-8").splitlines(),
        )

    def test_the_list_is_what_ruff_enables_without_a_config(self):
        self.assertEqual(
            enabled_rules(ruff_executable(), "--isolated"), default_rules()
        )

    def test_the_project_config_enables_every_default_rule(self):
        missing = default_rules() - enabled_rules(ruff_executable())
        self.assertEqual(sorted(missing), [])
