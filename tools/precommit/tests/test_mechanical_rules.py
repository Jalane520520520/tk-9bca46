"""The mechanical-mistake rules, semgrep-mechanical.yml, and the one command that runs them.

Each reported case is a line that really shipped and was caught only by a person; each
clean case is the accepted way to write it, copied from the project. Semgrep runs on a
file at the path the line came from, with the flags the hook and CI use.
Run: python3 -m unittest discover -s tools/precommit/tests -p "test_mechanical_rules.py"
"""

import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from support import PRECOMMIT, PROJECT, check_mechanical, run, semgrep_on

RULES = PROJECT / "semgrep-mechanical.yml"
COMMENT_RULE = "comment-with-date-or-ticket"
SKIP_RULE = "skip-without-platform-reason"
MADE_UP_DATA_RULE = "test-makes-up-data"
CLIENT_TEXT_RULE = "client-text-outside-catalog"
ALL_RULES = (COMMENT_RULE, SKIP_RULE, MADE_UP_DATA_RULE, CLIENT_TEXT_RULE)
FIXTURES = Path(__file__).resolve().parent / "fixtures"
NO_BASE = "0" * 40


def rule_ids(source, name):
    """Rule ids Semgrep reports on `source` saved as `name` in a scratch project."""
    exit_code, output = semgrep_on(source, name, RULES)
    found = {rule for rule in ALL_RULES if rule in output}
    if exit_code != (1 if found else 0):
        raise AssertionError(
            f"exit code {exit_code} for {sorted(found)}:\n{output}"
        )
    return found


class Comments(unittest.TestCase):
    def test_a_dated_comment_in_the_clients_ini_is_reported(self):
        # The client's staff read these comments, so a date there reads as unprofessional.
        source = "; 报警值由管理员在软件里填；新装好时没有（2026-12-18）\n限值说明 =\n"
        for name in ("report.ini", "ci/app/report.ini"):
            with self.subTest(name):
                self.assertEqual(rule_ids(source, name), {COMMENT_RULE})

    def test_ticket_numbers_and_short_dates_in_code_comments_are_reported(self):
        for line in (
            "outer = read_json(path)  # damaged: set aside (ticket 50)\n",
            "x = 1  # 开发机：硬件 UUID；uuid.getnode() 是会变的私有网卡地址（10-31 三天换 3 次码）\n",
        ):
            with self.subTest(line):
                self.assertEqual(
                    rule_ids(line, "spm_report/auth.py"), {COMMENT_RULE}
                )

    def test_point_names_ranges_and_plain_comments_are_clean(self):
        # Point names like BT-12-02 and ranges like 4.5–7.1 look like dates but are not.
        ini = "; 测点示意图：把“设备编号.png”（例如 A-0002.png）放进这个文件夹，报告自动插入\n"
        self.assertEqual(rule_ids(ini, "report.ini"), set())
        code = "x = 1  # point BT-12-02, 预警 4.5–7.1\n"
        self.assertEqual(rule_ids(code, "spm_report/auth.py"), set())


class Skips(unittest.TestCase):
    def test_a_skip_on_a_missing_tool_or_file_is_reported(self):
        for call in (
            'self.skipTest("这台电脑装了 pyodbc")',
            'self.skipTest("没有交付文件夹")',
            'self.skipTest(f"没有 Chrome：{e}")',
        ):
            with self.subTest(call):
                source = f"def test_x(self):\n    {call}\n"
                self.assertEqual(
                    rule_ids(source, "tests/test_x.py"), {SKIP_RULE}
                )

    def test_a_skip_condition_that_is_not_the_platform_is_reported(self):
        for skip in (
            '@unittest.skipIf(sync_playwright is None, "没有 Playwright")\n',
            '@unittest.skipUnless(HAS_TK, "没有 tkinter：用 /usr/bin/python3 跑")\n',
        ):
            with self.subTest(skip):
                source = f"import unittest\n\n\n{skip}class T(unittest.TestCase):\n    pass\n"
                self.assertEqual(
                    rule_ids(source, "tests/test_x.py"), {SKIP_RULE}
                )
        source = "def test_x(self):\n    raise unittest.SkipTest(NO_CHROME.format(e))\n"
        self.assertEqual(
            rule_ids(source, "tests/test_page_script.py"), {SKIP_RULE}
        )

    def test_a_platform_skip_is_clean(self):
        source = (
            "import sys\nimport unittest\n\nimport pytest\n\n\n"
            '@unittest.skipUnless(sys.platform == "darwin", "只管 Mac")\n'
            "class T(unittest.TestCase):\n    pass\n\n\n"
            '@pytest.mark.skipif(sys.platform != "win32", reason="asks the Windows shell")\n'
            "def test_y():\n    pass\n"
        )
        self.assertEqual(rule_ids(source, "tests/test_x.py"), set())


class MadeUpData(unittest.TestCase):
    def test_the_real_hand_made_round_trip_test_is_reported_on_each_made_up_line(
        self,
    ):
        # The round-trip test as it was first written, byte for byte: a hand-made Reading,
        # a mock Source class and two hand-made Machines, each a separate finding.
        source = (FIXTURES / "ticket48_test_roundtrip.py.txt").read_text(
            encoding="utf-8"
        )
        exit_code, output = semgrep_on(
            source, "tests/test_roundtrip.py", RULES, "--json"
        )
        self.assertEqual(exit_code, 1, output)
        findings = [
            (finding["check_id"].rsplit(".", 1)[-1], finding["start"]["line"])
            for finding in json.loads(output)["results"]
        ]
        self.assertEqual(
            sorted(findings),
            [(MADE_UP_DATA_RULE, line) for line in (34, 37, 44, 45)],
        )

    def test_a_made_up_database_is_reported(self):
        source = (
            "db.execute(\"INSERT INTO COMPREG VALUES ('   Z-0009', '水泵')\")\n"
        )
        self.assertEqual(
            rule_ids(source, "tests/test_rows_per_point.py"),
            {MADE_UP_DATA_RULE},
        )

    def test_one_value_changed_in_the_recorded_export_is_clean(self):
        source = (
            "from tests import real_export\n\n"
            "real_export.one_value_changed(\n"
            '    web.STATE["source"], MACHINE, POINT, "速度 RMS", 4.8\n'
            ")\n"
        )
        self.assertEqual(rule_ids(source, "tests/test_edges.py"), set())


# The 404 reply of PR 25, where Jalane asked for the wording to change.
PR25_NOT_FOUND = (
    "class RouteMixin(HandlerBase):\n"
    "    def _post_not_found(self, u, f, user):\n"
    '        return self._send(page("没有这个页面"), 404)\n'
)


class ClientText(unittest.TestCase):
    def test_pr25s_missing_page_text_outside_the_catalog_is_reported(self):
        self.assertEqual(
            rule_ids(PR25_NOT_FOUND, "spm_report/web_dispatch.py"),
            {CLIENT_TEXT_RULE},
        )

    def test_the_same_text_inside_the_catalog_is_clean(self):
        source = 'NO_SUCH_PAGE = "没有这个页面"\n'
        self.assertEqual(rule_ids(source, "spm_report/messages.py"), set())

    def test_text_in_an_f_string_a_constant_or_embedded_script_is_reported(
        self,
    ):
        # Shipped forms: a refusal built with a number, a module constant, and a
        # message inside the JavaScript a page module holds as a Python string.
        for line in (
            'PICTURE_TOO_BIG = f"图片超过 {PICTURE_LIMIT // (1024 * 1024)} MB，请压缩后重试"\n',
            'TOO_BIG = "提交的内容太大，请刷新页面后重试。"\n',
            'SCRIPT = """\nfunction f() {\n  alert(\'请先选择设备\');\n}\n"""\n',
            'MARK = "（"\n',
        ):
            with self.subTest(line):
                self.assertEqual(
                    rule_ids(line, "spm_report/web_routes.py"),
                    {CLIENT_TEXT_RULE},
                )

    def test_docstrings_comments_and_plain_text_are_clean(self):
        source = (
            "#!/usr/bin/env python\n"
            '"""模块说明：只给我们看。\n第二行。"""\n'
            "\n"
            "import html  # 注释也只给我们看\n"
            "\n\n"
            "class Page:\n"
            '    """类说明。"""\n'
            "\n"
            "    def body(self):\n"
            '        """方法说明。"""\n'
            '        return html.escape("plain ascii")\n'
        )
        self.assertEqual(rule_ids(source, "spm_report/web_login.py"), set())

    def test_text_outside_spm_report_and_in_selfcheck_is_not_client_text(self):
        line = 'NOTE = "自检结果发给供应商"\n'
        for name in ("spm_report/selfcheck.py", "tests/test_x.py"):
            with self.subTest(name):
                self.assertEqual(rule_ids(line, name), set())


AUTH_OLD = (
    "def load(path):\n"
    "    outer = state_files.read_json(\n"
    "        path, None, dict\n"
    "    )  # damaged: set aside (ticket 50)\n"
    "    return outer\n"
)
HANDOVER_OLD = (
    "def test_key(self):\n"
    '    keys = sorted((DEAL / "out").glob("交客户_v*/key.pem"))\n'
    "    if not keys:\n"
    "        return\n"
)
NEW_DATED_LINE = "    x = 1  # 开发机：硬件 UUID；uuid.getnode() 是会变的私有网卡地址（10-31 三天换 3 次码）\n"
NEW_CLIENT_TEXT = '\n\ndef refuse():\n    return page("没有这个页面"), 404\n'
NEW_SKIP = HANDOVER_OLD.replace("return", 'self.skipTest("没有交付文件夹")')
COPIED = (
    "semgrep-mechanical.yml",
    ".semgrepignore",
    "report.ini",
    "settings.example.ini",
    "ci/app/report.ini",
    "ci/app/settings.example.ini",
    "tools/precommit/check_mechanical.py",
    "tools/precommit/stage_for_ci.sh",
    "tools/precommit/tests/support.py",
)


class ScratchRepo(unittest.TestCase):
    """A git repo whose files already hold old violations, as the project does until
    they are cleaned; it runs the check with the hook's environment."""

    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.repo = Path(scratch.name)
        for name in COPIED:
            (self.repo / name).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(PROJECT / name, self.repo / name)
        self.write("spm_report/auth.py", AUTH_OLD)
        self.write("tests/test_handover_key.py", HANDOVER_OLD)
        self.git("init", "-q", "-b", "main")

    def write(self, name, text):
        path = self.repo / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    def git(self, *args):
        return subprocess.run(
            ["git", *args],
            cwd=self.repo,
            check=True,
            capture_output=True,
            text=True,
        ).stdout.strip()

    def commit(self, message):
        self.git("add", "-A")
        self.git(
            "-c",
            "user.name=t",
            "-c",
            "user.email=t@t",
            "commit",
            "-qm",
            message,
        )

    def shell(self, command):
        result = subprocess.run(
            ["sh", "-c", command],
            cwd=self.repo,
            env=run.tool_env(),
            capture_output=True,
            text=True,
            check=False,
        )
        return result.returncode, result.stdout + result.stderr

    def hook(self, *files):
        """The hook's own check:mechanical command on the staged `files`."""
        self.git("add", "-A")
        commands, globs = run.load_config(PRECOMMIT / "package.json")
        todo = {
            key: command
            for key, command, _ in run.plan(commands, globs, list(files))
        }
        return self.shell(todo["check:mechanical"])

    def whole_project(self):
        """What check-commit.sh runs: the script with no files scans every path."""
        self.git("add", "-A")
        return self.shell("python3 tools/precommit/check_mechanical.py")


class OnlyNewLinesBlock(ScratchRepo):
    def setUp(self):
        super().setUp()
        self.commit("base")

    def test_an_edit_beside_an_old_dated_comment_passes(self):
        self.write(
            "spm_report/auth.py",
            AUTH_OLD.replace("return outer", "return outer or {}"),
        )
        exit_code, output = self.hook("spm_report/auth.py")
        self.assertEqual(exit_code, 0, output)

    def test_editing_the_line_that_carries_an_old_dated_comment_blocks(self):
        # Whoever touches a line cleans it; the old comment is no excuse to keep it.
        self.write(
            "spm_report/auth.py", AUTH_OLD.replace("    )  #", "    ) or {}  #")
        )
        exit_code, output = self.hook("spm_report/auth.py")
        self.assertEqual(exit_code, 1, output)
        self.assertIn(COMMENT_RULE, output)

    def test_a_new_dated_comment_is_blocked(self):
        self.write("spm_report/auth.py", AUTH_OLD + NEW_DATED_LINE)
        exit_code, output = self.hook("spm_report/auth.py")
        self.assertEqual(exit_code, 1, output)
        self.assertIn(COMMENT_RULE, output)

    def test_a_new_skip_in_a_test_file_is_blocked(self):
        self.write("tests/test_handover_key.py", NEW_SKIP)
        exit_code, output = self.hook("tests/test_handover_key.py")
        self.assertEqual(exit_code, 1, output)
        self.assertIn(SKIP_RULE, output)

    def test_new_client_text_in_an_old_module_is_blocked(self):
        self.write("spm_report/auth.py", AUTH_OLD + NEW_CLIENT_TEXT)
        exit_code, output = self.hook("spm_report/auth.py")
        self.assertEqual(exit_code, 1, output)
        self.assertIn(CLIENT_TEXT_RULE, output)

    def test_an_edit_beside_old_client_text_passes(self):
        self.write("spm_report/auth.py", AUTH_OLD + NEW_CLIENT_TEXT)
        self.commit("old client text")
        self.write(
            "spm_report/auth.py",
            (AUTH_OLD + NEW_CLIENT_TEXT).replace(
                "return outer", "return outer or {}"
            ),
        )
        exit_code, output = self.hook("spm_report/auth.py")
        self.assertEqual(exit_code, 0, output)

    def test_the_whole_project_check_blocks_a_new_skip_and_passes_old_lines(
        self,
    ):
        exit_code, output = self.whole_project()
        self.assertEqual(exit_code, 0, output)
        self.write("tests/test_handover_key.py", NEW_SKIP)
        exit_code, output = self.whole_project()
        self.assertEqual(exit_code, 1, output)
        self.assertIn(SKIP_RULE, output)


class FirstPushInCi(ScratchRepo):
    """A branch's first push has no base commit in the push event; CI must still judge
    only what the branch adds over main."""

    def setUp(self):
        super().setUp()
        self.commit("main")
        self.git("update-ref", "refs/remotes/origin/main", "HEAD")
        self.git("checkout", "-q", "-b", "feature")

    def stage_for_ci(self, base):
        exit_code, output = self.shell(
            f"sh tools/precommit/stage_for_ci.sh {base}"
        )
        self.assertEqual(exit_code, 0, output)

    def test_old_lines_pass_and_a_new_skip_blocks(self):
        self.write(
            "spm_report/auth.py",
            AUTH_OLD.replace("return outer", "return outer or {}"),
        )
        self.commit("clean edit")
        self.stage_for_ci(NO_BASE)
        exit_code, output = self.whole_project()
        self.assertEqual(exit_code, 0, output)
        self.write("tests/test_handover_key.py", NEW_SKIP)
        exit_code, output = self.whole_project()
        self.assertEqual(exit_code, 1, output)
        self.assertIn(SKIP_RULE, output)

    def test_a_pull_request_is_judged_against_its_base(self):
        base = self.git("rev-parse", "HEAD")
        self.write("tests/test_handover_key.py", NEW_SKIP)
        self.commit("new skip")
        self.stage_for_ci(base)
        self.assertEqual(self.git("rev-parse", "HEAD"), base)
        exit_code, output = self.whole_project()
        self.assertEqual(exit_code, 1, output)
        self.assertIn(SKIP_RULE, output)


class NoCommitYet(ScratchRepo):
    def test_every_finding_counts_in_a_repo_with_no_commit(self):
        # Without a commit there is nothing old, so every finding is new.
        exit_code, output = self.whole_project()
        self.assertEqual(exit_code, 1, output)
        self.assertIn(COMMENT_RULE, output)


class OneCommand(unittest.TestCase):
    """The hook and check-commit.sh call one script, which alone holds the paths and the
    Semgrep flags; a second copy would drift."""

    def test_the_hook_calls_the_script_on_its_files(self):
        package = json.loads(
            (PRECOMMIT / "package.json").read_text(encoding="utf-8")
        )
        self.assertEqual(
            package["scripts"]["check:mechanical"],
            "python3 tools/precommit/check_mechanical.py {files}",
        )

    def test_the_hooks_file_patterns_stay_inside_the_scanned_paths(self):
        package = json.loads(
            (PRECOMMIT / "package.json").read_text(encoding="utf-8")
        )
        patterns = package["spm-precommit"]["globs"]["check:mechanical"]
        config_files = {
            "semgrep-mechanical.yml",
            "tools/precommit/check_mechanical.py",
        }
        for pattern in patterns:
            if pattern in config_files:
                continue
            with self.subTest(pattern):
                self.assertTrue(
                    any(
                        pattern == path or pattern.startswith(path + "/")
                        for path in check_mechanical.PATHS
                    )
                )
        self.assertTrue(config_files <= set(patterns))

    def test_check_commit_runs_the_script_and_holds_no_flags_of_its_own(self):
        lines = (
            (PROJECT / "scripts" / "check-commit.sh")
            .read_text(encoding="utf-8")
            .splitlines()
        )
        self.assertIn('run "$PY" tools/precommit/check_mechanical.py', lines)
        self.assertFalse(
            any(
                "semgrep-mechanical.yml" in line
                for line in lines
                if line.startswith("run ")
            )
        )

    def test_ci_stages_through_the_script(self):
        ci = (PROJECT / ".github" / "workflows" / "checks.yml").read_text(
            encoding="utf-8"
        )
        self.assertIn('sh tools/precommit/stage_for_ci.sh "$BASE"', ci)
        self.assertNotIn("update-ref -d HEAD", ci)


if __name__ == "__main__":
    unittest.main()
