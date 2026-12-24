"""The check tools' settings match docs/check-tool-settings.md (ticket 58).

A setting changed in pyproject.toml, .prettierrc.json, .importlinter,
scripts/check-commit.sh, the commit hook's tools/precommit/package.json or the
CI workflow without its row in the table, or a row changed without the
setting, fails here.
"""

import configparser
import json
import re
import shlex
import tomllib
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TABLE = ROOT / "docs" / "check-tool-settings.md"
COLUMNS = ["Tool", "Setting", "Official default", "Ours", "Why ours differs"]
# Which files a tool looks at, not how strict it is.
FILE_SCOPE = {"include", "paths", "extend-exclude", "force-exclude", "source"}


def table_rows(text):
    """The table's rows as dicts keyed by COLUMNS."""
    lines = [line for line in text.splitlines() if line.startswith("|")]
    cells = [
        [
            cell.strip().replace("\\*", "*")
            for cell in line.strip("|").split("|")
        ]
        for line in lines
    ]
    if cells[0] != COLUMNS:
        raise ValueError(f"table header is {cells[0]}, expected {COLUMNS}")
    return [dict(zip(COLUMNS, row, strict=True)) for row in cells[2:]]


def toml_text(value):
    return str(value).lower() if isinstance(value, bool) else str(value)


def section_settings(tool, section, defaults):
    """Every key of a pyproject section; a row whose key is absent reads as its default."""
    found = {
        (tool, key): toml_text(value)
        for key, value in section.items()
        if key not in FILE_SCOPE and not isinstance(value, dict)
    }
    for key, default in defaults.items():
        found.setdefault((tool, key), default)
    return found


def semgrep_settings(script):
    configs, excluded = [], []
    joined = script.replace("\\\n", " ")
    for line in joined.splitlines():
        words = shlex.split(line, comments=True)
        if len(words) < 2 or words[0] != "run" or "semgrep" not in words[1]:
            continue
        for flag, value in zip(words, words[1:]):
            if flag == "--config":
                configs.append(value)
            if flag == "--exclude-rule":
                excluded.append(value)
    return {
        ("semgrep", "config"): ", ".join(configs) or "none",
        ("semgrep", "exclude-rule"): ", ".join(excluded) or "none",
    }


def vulture_command_settings(commands):
    """A --min-confidence given to vulture on its command line, if any."""
    found = []
    for command in commands:
        words = shlex.split(command, comments=True)
        if not any("vulture" in word for word in words[:2]):
            continue
        for flag, value in zip(words, words[1:]):
            if flag == "--min-confidence":
                found.append(value)
    if not found:
        return {}
    return {("vulture", "min_confidence"): ", ".join(found)}


def prettier_settings(config):
    found = {
        ("prettier", key): toml_text(value)
        for key, value in config.items()
        if key != "overrides"
    }
    for override in config.get("overrides", []):
        files = ", ".join(override["files"])
        for key, value in override["options"].items():
            found[("prettier", f"{key} for {files}")] = toml_text(value)
    return found


def configured_settings(root):
    """(tool, setting) -> our value, read from the tools' own files."""
    project = tomllib.loads((root / "pyproject.toml").read_text("utf-8"))
    tools = project["tool"]
    found = {}
    found |= section_settings("ruff", tools["ruff"], {})
    found |= section_settings("ruff format", tools["ruff"]["format"], {})
    found |= section_settings("pyright", tools["pyright"], {})
    found |= section_settings(
        "vulture", tools.get("vulture", {}), {"min_confidence": "0"}
    )
    found |= section_settings("coverage", tools["coverage"]["run"], {})
    found |= section_settings(
        "coverage", tools["coverage"]["report"], {"fail_under": "0.0"}
    )
    check_commit = (root / "scripts" / "check-commit.sh").read_text("utf-8")
    found |= semgrep_settings(check_commit)
    hook = json.loads(
        (root / "tools" / "precommit" / "package.json").read_text("utf-8")
    )
    found |= vulture_command_settings(
        [
            *check_commit.replace("\\\n", " ").splitlines(),
            *hook["scripts"].values(),
        ]
    )
    found |= prettier_settings(
        json.loads((root / ".prettierrc.json").read_text("utf-8"))
    )
    workflow = (root / ".github" / "workflows" / "checks.yml").read_text(
        "utf-8"
    )
    timeouts = set(re.findall(r"--timeout=(\d+)", workflow))
    found[("pytest-timeout", "timeout")] = ", ".join(sorted(timeouts)) or "none"
    contracts = configparser.ConfigParser()
    contracts.read(root / ".importlinter", encoding="utf-8")
    found[("import-linter", "contracts")] = str(
        sum(
            s.startswith("importlinter:contract:") for s in contracts.sections()
        )
    )
    return found


class SettingsMatchTheTable(unittest.TestCase):
    def setUp(self):
        self.rows = table_rows(TABLE.read_text("utf-8"))
        self.table = {(r["Tool"], r["Setting"]): r for r in self.rows}
        self.configured = configured_settings(ROOT)

    def test_every_setting_has_a_row_and_every_row_a_setting(self):
        self.assertEqual(sorted(self.configured), sorted(self.table))

    def test_each_row_shows_our_value(self):
        for key, ours in self.configured.items():
            with self.subTest(key):
                self.assertEqual(self.table[key]["Ours"], ours)

    def test_a_setting_that_differs_from_the_default_says_why(self):
        for key, row in self.table.items():
            if row["Ours"] != row["Official default"]:
                with self.subTest(key):
                    self.assertTrue(row["Why ours differs"])

    def test_one_row_per_setting(self):
        self.assertEqual(len(self.rows), len(self.table))


class ReadingTheSettings(unittest.TestCase):
    def test_a_semgrep_flag_on_a_continued_line_is_read(self):
        script = (
            'run "${B}semgrep" --config a.yml --quiet \\\n'
            "    --exclude-rule some.rule spm_report\n"
            "# run semgrep --config not-a-run-line\n"
        )
        self.assertEqual(
            semgrep_settings(script),
            {
                ("semgrep", "config"): "a.yml",
                ("semgrep", "exclude-rule"): "some.rule",
            },
        )

    def test_a_vulture_flag_in_the_hook_or_the_script_is_read(self):
        self.assertEqual(
            vulture_command_settings(
                ['run "${B}vulture"', "vulture spm_report --min-confidence 80"]
            ),
            {("vulture", "min_confidence"): "80"},
        )
        self.assertEqual(vulture_command_settings(['run "${B}vulture"']), {})

    def test_an_absent_key_reads_as_its_default(self):
        self.assertEqual(
            section_settings("coverage", {}, {"fail_under": "0.0"}),
            {("coverage", "fail_under"): "0.0"},
        )

    def test_a_changed_value_no_longer_matches_its_row(self):
        rows = table_rows(TABLE.read_text("utf-8"))
        row = next(r for r in rows if r["Setting"] == "typeCheckingMode")
        changed = section_settings("pyright", {"typeCheckingMode": "basic"}, {})
        self.assertNotEqual(
            changed[("pyright", "typeCheckingMode")], row["Ours"]
        )

    def test_a_prettier_override_is_its_own_setting(self):
        config = {
            "tabWidth": 4,
            "overrides": [{"files": ["*.md"], "options": {"tabWidth": 2}}],
        }
        self.assertEqual(
            prettier_settings(config),
            {
                ("prettier", "tabWidth"): "4",
                ("prettier", "tabWidth for *.md"): "2",
            },
        )


if __name__ == "__main__":
    unittest.main()
