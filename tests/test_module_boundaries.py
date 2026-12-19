"""Rules about how modules use each other that ruff does not enforce here.

PLC2701 does not see an import from another module of the same package, and the
clock ban (TID251) matches a call by the name it was imported under, so both
need a test."""

import ast
import configparser
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PACKAGE = ROOT / "spm_report"


def trees():
    for path in sorted(PACKAGE.rglob("*.py")):
        yield path, ast.parse(path.read_text("utf-8"))


def is_private(name: str) -> bool:
    return name.startswith("_") and not name.startswith("__")


def module_names():
    names = {p.stem for p in PACKAGE.glob("*.py")}
    return names | {p.name for p in PACKAGE.iterdir() if p.is_dir()}


def chain(node):
    """['web', 'datetime', 'datetime', 'now'] for web.datetime.datetime.now."""
    names = []
    while isinstance(node, ast.Attribute):
        names.append(node.attr)
        node = node.value
    if isinstance(node, ast.Name):
        names.append(node.id)
    return names[::-1]


class PrivateNames(unittest.TestCase):
    def test_no_module_imports_another_modules_private_name(self):
        found = []
        for path, tree in trees():
            for node in ast.walk(tree):
                if isinstance(node, ast.ImportFrom) and (
                    node.module or ""
                ).startswith("spm_report"):
                    found += [
                        f"{path.name}: {a.name} from {node.module}"
                        for a in node.names
                        if is_private(a.name)
                    ]
        self.assertEqual(found, [])

    def test_no_module_reads_a_private_name_off_another_module(self):
        modules = module_names()
        found = []
        for path, tree in trees():
            bound = set()
            for node in ast.walk(tree):
                if isinstance(node, ast.ImportFrom) and (
                    node.module or ""
                ).startswith("spm_report"):
                    bound |= {
                        a.asname or a.name
                        for a in node.names
                        if a.name in modules
                    }
            for node in ast.walk(tree):
                if (
                    isinstance(node, ast.Attribute)
                    and is_private(node.attr)
                    and isinstance(node.value, ast.Name)
                    and node.value.id in bound
                ):
                    found.append(f"{path.name}: {node.value.id}.{node.attr}")
        self.assertEqual(found, [])


class TheClock(unittest.TestCase):
    def test_no_clock_is_read_through_another_name_that_the_ban_cannot_see(
        self,
    ):
        found = []
        for path, tree in trees():
            for node in ast.walk(tree):
                if not isinstance(node, ast.Call):
                    continue
                names = chain(node.func)
                hidden = (
                    names[-3:] == ["datetime", "datetime", "now"]
                    or names[-3:] == ["datetime", "date", "today"]
                    or names[-2:] == ["time", "time"]
                ) and len(names) > (2 if names[-1] == "time" else 3)
                if hidden:
                    found.append(f"{path.name}:{node.lineno} {'.'.join(names)}")
        self.assertEqual(found, [])


class ImportContracts(unittest.TestCase):
    def contracts(self):
        parser = configparser.ConfigParser()
        parser.read(ROOT / ".importlinter", encoding="utf-8")
        return {
            name: {
                key: [m for m in parser[name][key].split() if m]
                for key in parser[name]
                if key.endswith("modules") or key == "ignore_imports"
            }
            for name in parser.sections()
            if name.startswith("importlinter:contract:")
        }

    def test_every_web_module_is_named_in_every_contract_that_lists_them(self):
        web = {"spm_report.web"} | {
            f"spm_report.{p.stem}" for p in PACKAGE.glob("web_*.py")
        }
        lists = [
            (name, key, set(modules))
            for name, parts in self.contracts().items()
            for key, modules in parts.items()
            if web & set(modules)
        ]
        self.assertGreaterEqual(len(lists), 4)
        for name, key, modules in lists:
            with self.subTest(contract=name, side=key):
                self.assertEqual(sorted(web - modules), [])

    def test_the_renderers_are_all_under_the_renderer_contracts(self):
        renderers = {
            f"spm_report.{p.stem}" for p in PACKAGE.glob("render_*.py")
        }
        contracts = self.contracts()
        pure = contracts["importlinter:contract:render-is-pure"]
        leaf = contracts["importlinter:contract:sources-are-a-leaf"]
        self.assertEqual(sorted(renderers - set(pure["source_modules"])), [])
        self.assertEqual(sorted(renderers - set(leaf["forbidden_modules"])), [])

    def test_no_import_is_waved_through(self):
        for name, parts in self.contracts().items():
            with self.subTest(contract=name):
                self.assertNotIn("ignore_imports", parts)
