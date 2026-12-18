import os
import shlex
import subprocess
import sys
import unittest

from support import (
    BAD_JSON,
    BAD_MD,
    GIST_EDITORCONFIG,
    GOOD_JSON,
    GOOD_MD,
    LIMIT_BYTES,
    PROJ_REL,
    HookCase,
    exact,
)


class PrettierTests(HookCase):
    def test_bad_json_blocked_with_exact_fix_command(self):
        self.repo.write("data/a.json", BAD_JSON)
        self.repo.add("data/a.json")
        rc, out = self.repo.commit()
        self.assertBlocked(rc, out, f"{PROJ_REL}/data/a.json")
        proj = os.path.realpath(self.repo.proj)
        self.assertIn("cd " + shlex.quote(proj), out)
        self.assertIn("tools/precommit/node_modules/.bin/prettier --write", out)
        self.assertIn("data/a.json", out)

    def test_printed_fix_command_really_fixes_the_file(self):
        self.repo.write("a.json", BAD_JSON)
        self.repo.add("a.json")
        _, out = self.repo.commit()
        line = next(ln for ln in out.splitlines() if "prettier --write" in ln)
        r = subprocess.run(
            line.strip(),
            shell=True,
            cwd="/",
            env=self.repo.env,
            capture_output=True,
        )
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(
            (self.repo.proj / "a.json").read_text(),
            '{ "a": 1, "b": [1, 2, 3] }\n',
        )
        self.repo.add("a.json")
        self.assertPasses(*self.repo.commit())

    def test_good_json_passes(self):
        self.repo.write("a.json", GOOD_JSON)
        self.repo.add("a.json")
        self.assertPasses(*self.repo.commit())

    def test_bad_markdown_blocked(self):
        self.repo.write("notes/a.md", BAD_MD)
        self.repo.add("notes/a.md")
        rc, out = self.repo.commit()
        self.assertBlocked(rc, out, f"{PROJ_REL}/notes/a.md")

    def test_good_markdown_passes(self):
        self.repo.write("a.md", GOOD_MD)
        self.repo.add("a.md")
        self.assertPasses(*self.repo.commit())

    def test_other_supported_types_are_checked(self):
        bad = {
            "a.js": "const a = {b:1}\n",
            "a.ts": "const a : number=1\n",
            "a.css": "a{color:red}\n",
            "a.html": "<!doctype html><html><body><ul><li>one</li><li>two</li></ul><p>text</p></body></html>\n",
            "a.yaml": "a:   1\nb: [1,2]\n",
            "a.yml": "a:   1\n",
        }
        for name, text in bad.items():
            self.repo.write(name, text)
        self.repo.add(*bad)
        rc, out = self.repo.commit()
        self.assertNotEqual(rc, 0, out)
        for name in bad:
            self.assertIn(f"{PROJ_REL}/{name}", out)

    def test_python_files_are_left_to_ruff(self):
        self.repo.write("a.py", "x   =   {'a':1}\n")
        self.repo.add("a.py")
        self.assertPasses(*self.repo.commit())

    def test_unsupported_extensions_pass(self):
        self.repo.write("a.txt", "a   b\n\n\n")
        self.repo.write("a.sql", "select   1 ;\n")
        self.repo.add("a.txt", "a.sql")
        self.assertPasses(*self.repo.commit())

    def test_prettierignore_is_respected(self):
        self.repo.write("out/gen.json", BAD_JSON)
        self.repo.write("evidence/e.json", BAD_JSON)
        self.repo.add("out/gen.json", "evidence/e.json")
        self.assertPasses(*self.repo.commit())

    def test_unparseable_json_is_reported_not_crashed(self):
        self.repo.write("a.json", '{"a": ,}\n')
        self.repo.add("a.json")
        rc, out = self.repo.commit()
        self.assertBlocked(rc, out, f"{PROJ_REL}/a.json", "cannot parse")
        self.assertNotIn("Traceback", out)

    def test_works_with_the_gist_editorconfig_present(self):
        samples = {
            "a.js": "function f(a,b){if(a){return b}\nreturn a}\n",
            "a.css": ".a{color:red;margin:0 auto}\n",
            "a.html": "<ul><li>one</li><li>two</li></ul>\n",
            "a.json": '{"a":{"b":[1,2]},"c":"d"}\n',
            "a.yaml": "a:\n    b: 1\n    c: [1,2]\n",
            "a.md": "# T\n\n* a\n    * b\n\n1. x\n2. y\n",
        }
        prettier = self.repo.proj / "tools/precommit/node_modules/.bin/prettier"

        def fmt():
            for name, text in samples.items():
                self.repo.write(name, text)
            subprocess.run(
                [str(prettier), "--write", *samples],
                cwd=self.repo.proj,
                env=self.repo.env,
                check=True,
                capture_output=True,
            )
            return {n: (self.repo.proj / n).read_bytes() for n in samples}

        without = fmt()
        self.repo.write(".editorconfig", GIST_EDITORCONFIG)
        with_ec = fmt()
        self.assertEqual(without, with_ec)
        self.repo.add(*samples)
        self.assertPasses(*self.repo.commit())


class PrettierEnvironment(HookCase):
    with_prettier = False

    def test_missing_prettier_fails_with_install_command(self):
        self.repo.write("a.json", GOOD_JSON)
        self.repo.add("a.json")
        rc, out = self.repo.commit()
        self.assertBlocked(
            rc, out, "not installed", "npm ci", "tools/precommit"
        )

    def test_missing_prettier_does_not_block_commits_with_nothing_to_format(
        self,
    ):
        self.repo.write("a.py", "x = 1\n")
        self.repo.add("a.py")
        self.assertPasses(*self.repo.commit())

    def test_missing_prettier_still_reports_size_problems(self):
        self.repo.write("a.json", GOOD_JSON)
        self.repo.write("big.py", exact(LIMIT_BYTES + 4))
        self.repo.add("a.json", "big.py")
        rc, out = self.repo.commit()
        self.assertBlocked(rc, out, "not installed", f"{PROJ_REL}/big.py")


class PrettierBroken(HookCase):
    def test_node_missing_says_so(self):
        self.repo.env["PATH"] = "/usr/bin:/bin"
        self.repo.env["SPM_HOOK_PYTHON"] = sys.executable
        self.repo.write("a.json", GOOD_JSON)
        self.repo.add("a.json")
        rc, out = self.repo.commit()
        self.assertBlocked(rc, out, "Node.js", "npm ci")

    def test_wrong_prettier_version_fails(self):
        pkg = self.repo.proj / "tools/precommit/package.json"
        pkg.write_text(pkg.read_text().replace("3.10.3", "3.0.0"))
        self.repo.write("a.json", GOOD_JSON)
        self.repo.add("a.json")
        rc, out = self.repo.commit()
        self.assertBlocked(rc, out, "3.0.0", "3.10.3", "npm ci")


class BothChecksTogether(HookCase):
    def test_size_and_prettier_failures_are_reported_in_one_run(self):
        self.repo.write("a.json", BAD_JSON)
        self.repo.write("big.py", exact(LIMIT_BYTES + 4))
        self.repo.add("a.json", "big.py")
        rc, out = self.repo.commit()
        self.assertBlocked(rc, out, f"{PROJ_REL}/a.json", f"{PROJ_REL}/big.py")


if __name__ == "__main__":
    unittest.main()
