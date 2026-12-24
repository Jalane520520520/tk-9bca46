"""The full suite runs every test, and every package the tests import is pinned.

Two guards against a test file that quietly never runs: a skip list in
scripts/run-suite.sh, and a test import that no requirements file pins (the
36 tests of three files that CI could not load because pypdf was missing).
"""

import ast
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SKIP_FLAGS = ("--ignore", "--deselect", "--ignore-glob", "-k ", "--lf")

# Import name -> name on PyPI, where they differ.
DIST = {"docx": "python-docx", "PIL": "pillow", "yaml": "pyyaml"}
# Windows-only or not on PyPI: imported inside Windows-only code.
WINDOWS_ONLY = {
    "win32api",
    "win32com",
    "win32con",
    "win32gui",
    "win32print",
    "winreg",
    "pythoncom",
    "pywintypes",
    "clr",
    "comtypes",
    "pywinauto",
    "msvcrt",
    "_winapi",
}


def pins(*files):
    names = set()
    for f in files:
        for line in (ROOT / f).read_text("utf-8").splitlines():
            m = re.match(r"([A-Za-z0-9_.-]+)==", line)
            if m:
                names.add(m.group(1).lower().replace("_", "-"))
    return names


def local_names():
    names = {"spm_report", "tests", "tools", "scripts"}
    for folder in ("tests", "tools", "scripts", "scripts/pytest_plugins"):
        for p in (ROOT / folder).glob("*.py"):
            names.add(p.stem)
    return names


def top_names(path):
    names = []
    for node in ast.walk(ast.parse(path.read_text("utf-8"))):
        if isinstance(node, ast.Import):
            names += [a.name for a in node.names]
        elif isinstance(node, ast.ImportFrom) and node.level == 0:
            names.append(node.module or "")
    return {n.split(".")[0] for n in names if n}


def imported_by_tests():
    found = {}
    for path in sorted((ROOT / "tests").glob("*.py")) + [
        ROOT / "tools" / "test_build_on_wuying.py"
    ]:
        for top in top_names(path):
            found.setdefault(top, path.name)
    return found


class FullSuite(unittest.TestCase):
    def test_run_suite_script_has_no_skip_list(self):
        script = (ROOT / "scripts" / "run-suite.sh").read_text("utf-8")
        code = [
            ln for ln in script.splitlines() if not ln.lstrip().startswith("#")
        ]
        hits = [ln for ln in code if any(f in ln for f in SKIP_FLAGS)]
        self.assertEqual(hits, [])

    def test_every_package_the_tests_import_is_pinned(self):
        pinned = pins("requirements.txt", "requirements-check.txt")
        local = local_names()
        missing = {}
        for top, where in imported_by_tests().items():
            if (
                top in sys.stdlib_module_names
                or top in local
                or top in WINDOWS_ONLY
                or top == "__future__"
            ):
                continue
            dist = DIST.get(top, top).lower().replace("_", "-")
            if dist not in pinned:
                missing[top] = where
        self.assertEqual(missing, {})

    def test_test_pins_stay_out_of_the_app(self):
        # requirements-check.txt holds what only the checks and tests use (openpyxl
        # reads the original Excel, ticket 57); requirements.txt is what the
        # installer ships, so a name in both would ship a test tool to the client.
        shared = pins("requirements.txt") & pins("requirements-check.txt")
        self.assertEqual(shared, set())

    def test_ci_installs_the_pins_the_tests_import(self):
        text = (ROOT / ".github" / "workflows" / "checks.yml").read_text(
            "utf-8"
        )
        greps = re.findall(r"grep -E '\^\(([^)]*)\)", text)
        self.assertEqual(len(greps), 2)
        windows = greps[1].split("|")
        pins = {
            line.split("==")[0].strip().lower()
            for line in (ROOT / "requirements-check.txt")
            .read_text("utf-8")
            .splitlines()
            if "==" in line and not line.startswith("#")
        }
        imported = set()
        # Tests import tools/ too (tools/check_measurement_truth.py reads openpyxl).
        sources = [
            *(ROOT / "tests").rglob("*.py"),
            *(ROOT / "tools").glob("*.py"),
        ]
        for path in sources:
            for node in ast.walk(ast.parse(path.read_text("utf-8"))):
                if isinstance(node, ast.Import):
                    imported |= {a.name.split(".")[0] for a in node.names}
                elif (
                    isinstance(node, ast.ImportFrom)
                    and node.module
                    and not node.level
                ):
                    imported.add(node.module.split(".")[0])
        # Every checking-tools pin a test imports is installed where the suite runs.
        needed = {pin for pin in pins if pin.replace("-", "_") in imported}
        self.assertEqual(needed - set(windows), set())
        for names in greps:
            self.assertIn("pypdf", names.split("|"))
            self.assertIn("openpyxl", names.split("|"))
