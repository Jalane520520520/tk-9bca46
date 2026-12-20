import json
import re
import sys
import unittest

from support import PRECOMMIT, PROJ_REL, HookCase


def configure(repo, scripts, globs=None):
    """Replace the checks of the scratch repo with simple shell commands."""
    data = {
        "name": "t",
        "scripts": {f"check:{k}": v for k, v in scripts.items()},
        "spm-precommit": {
            "globs": {f"check:{k}": v for k, v in (globs or {}).items()}
        },
    }
    target = repo.proj / "tools" / "precommit" / "package.json"
    target.write_text(json.dumps(data), encoding="utf-8")


def stage_py(repo, name="spm_report/a.py"):
    repo.write(name, "x = 1\n")
    repo.add(name)


class RunnerTest(HookCase):
    def test_one_line_per_check_with_seconds_and_a_total(self):
        configure(self.repo, {"one": "true", "two": "true"})
        stage_py(self.repo)
        rc, out = self.repo.commit()
        self.assertPasses(rc, out)
        self.assertRegex(out, r"ok\s+one\s+\d+\.\d\d s\n")
        self.assertRegex(out, r"ok\s+two\s+\d+\.\d\d s\n")
        self.assertRegex(out, r"total\s+\d+\.\d\d s\n")
        self.assertNotIn("OVER 3 s", out)

    def test_only_failed_checks_print_their_log_and_block(self):
        configure(
            self.repo,
            {
                "good": "echo GOOD-LOG-LINE",
                "bad": "echo BAD-LOG-LINE; exit 1",
            },
        )
        stage_py(self.repo)
        rc, out = self.repo.commit()
        self.assertBlocked(rc, out, "BAD-LOG-LINE", "FAILED bad")
        self.assertNotIn("GOOD-LOG-LINE", out)
        self.assertRegex(out, r"FAILED\s+bad\s+\d+\.\d\d s")
        self.assertRegex(out, r"ok\s+good\s+\d+\.\d\d s")
        self.assertEqual(self.repo.head(), "")

    def test_a_slow_check_is_marked_over_3_s_but_does_not_block(self):
        configure(self.repo, {"slow": "sleep 3.2", "fast": "true"})
        stage_py(self.repo)
        rc, out = self.repo.commit()
        self.assertPasses(rc, out)
        slow = [ln for ln in out.splitlines() if " slow " in ln]
        fast = [ln for ln in out.splitlines() if " fast " in ln]
        self.assertTrue(slow[0].endswith("OVER 3 s"), slow)
        self.assertNotIn("OVER", fast[0])
        total = [ln for ln in out.splitlines() if " total " in ln]
        self.assertTrue(total[0].endswith("OVER 3 s"), total)

    def test_checks_run_in_parallel(self):
        configure(self.repo, {"a": "sleep 1", "b": "sleep 1", "c": "sleep 1"})
        stage_py(self.repo)
        rc, out = self.repo.commit()
        self.assertPasses(rc, out)
        total = float(re.search(r"total\s+(\d+\.\d\d) s", out).group(1))
        self.assertLess(total, 2.0, out)

    def test_a_check_runs_only_when_a_staged_file_matches_its_globs(self):
        configure(
            self.repo,
            {"py": "true", "md": "echo MD-RAN; exit 1"},
            {"py": ["*.py"], "md": ["*.md"]},
        )
        stage_py(self.repo)
        rc, out = self.repo.commit()
        self.assertPasses(rc, out)
        self.assertNotIn("MD-RAN", out)
        self.assertRegex(out, r"skip\s+md\s+not needed")

    def test_files_placeholder_gets_only_the_matching_staged_files(self):
        configure(
            self.repo,
            {"list": "echo FILES=[{files}]; exit 1"},
            {"list": ["spm_report/*.py"]},
        )
        self.repo.write("spm_report/a.py", "x = 1\n")
        self.repo.write("spm_report/b.py", "x = 2\n")
        self.repo.write("notes/c.py", "x = 3\n")
        self.repo.write("spm_report/d.md", "# d\n")
        self.repo.add(
            "spm_report/a.py",
            "spm_report/b.py",
            "notes/c.py",
            "spm_report/d.md",
        )
        rc, out = self.repo.commit()
        self.assertBlocked(rc, out, "FILES=[spm_report/a.py spm_report/b.py]")

    def test_a_commit_outside_the_project_prints_and_runs_nothing(self):
        configure(self.repo, {"bad": "echo RAN >&2; exit 1"})
        self.repo.write("other/x.py", "x = 1\n", project=False)
        self.repo.add("other/x.py", project=False)
        rc, out = self.repo.commit("other/x.py", project=False)
        self.assertPasses(rc, out)
        self.assertNotIn("RAN", out)
        self.assertNotIn("pre-commit", out)

    def test_a_named_path_commit_ignores_other_staged_files(self):
        configure(
            self.repo,
            {"list": "echo FILES=[{files}]"},
            {"list": ["*.py"]},
        )
        self.repo.write("mine.py", "x = 1\n")
        self.repo.write("theirs.py", "x = 2\n")
        self.repo.add("mine.py", "theirs.py")
        rc, out = self.repo.commit("mine.py")
        self.assertPasses(rc, out)
        self.assertIn("1 staged file(s)", out)

    def test_a_missing_tool_blocks_with_a_clear_message(self):
        configure(self.repo, {"tool": "no-such-tool-anywhere --check"})
        stage_py(self.repo)
        rc, out = self.repo.commit()
        self.assertBlocked(rc, out, "not installed")


class RealPackageJson(unittest.TestCase):
    def setUp(self):
        data = json.loads((PRECOMMIT / "package.json").read_text("utf-8"))
        self.scripts = {
            k: v for k, v in data["scripts"].items() if k.startswith("check:")
        }
        self.globs = data["spm-precommit"]["globs"]

    def test_every_check_is_named_in_scripts(self):
        expected = {
            "check:format",
            "check:lint",
            "check:size",
            "check:prettier",
            "check:lines",
            "check:suppressions",
            "check:state-writes",
            "check:mechanical",
            "check:requirements-trace",
            "check:dead-code",
            "check:style",
            "check:package",
            "check:imports",
            "check:types",
        }
        self.assertEqual(set(self.scripts), expected)

    def test_every_glob_entry_belongs_to_a_script(self):
        self.assertLessEqual(set(self.globs), set(self.scripts))

    def test_the_commands_point_at_files_that_exist(self):
        root = PRECOMMIT.parent.parent
        for name, command in self.scripts.items():
            for word in command.split():
                if word.endswith(".py"):
                    self.assertTrue((root / word).exists(), (name, word))

    def test_the_project_folder_name_is_not_hard_coded(self):
        text = (PRECOMMIT / "package.json").read_text("utf-8")
        self.assertNotIn(PROJ_REL, text)
        self.assertNotIn("Galaxy", text)


class AppInterpreterTest(HookCase):
    """The checks that import the app run on the app's Python, not the tools' Python.

    CI has two virtual environments (workflow checks.yml): the app's, named by
    PYTHON, and the checking tools', first on PATH. Only the app's has the app's
    dependencies (docx, ...). Under that PATH a bare python3 is the tools one.
    """

    def stub(self, name, exit_code, say):
        path = self.bin / name
        path.write_text(f"#!/bin/sh\necho {say}\nexit {exit_code}\n")
        path.chmod(0o755)
        return str(path)

    def test_style_and_package_checks_use_python_from_the_environment(self):
        scripts = json.loads(
            (PRECOMMIT / "package.json").read_text(encoding="utf-8")
        )["scripts"]
        configure(
            self.repo,
            {
                "style": scripts["check:style"],
                "package": scripts["check:package"],
            },
            {"style": ["spm_report/*.py"], "package": ["spm_report/*"]},
        )
        self.bin = self.repo.top.parent / "bin"
        self.bin.mkdir()
        self.stub("python3", 1, "TOOLS-PYTHON-no-app-dependencies")
        app = self.stub("app-python", 0, "APP-PYTHON")
        # run.py puts TOOLS_BIN first on PATH, as CI does with its tools venv
        self.repo.env["TOOLS_BIN"] = str(self.bin)
        self.repo.env["PYTHON"] = app
        self.repo.env["SPM_HOOK_PYTHON"] = sys.executable
        stage_py(self.repo)
        rc, out = self.repo.commit()
        self.assertPasses(rc, out)
        self.assertNotIn("TOOLS-PYTHON", out)
