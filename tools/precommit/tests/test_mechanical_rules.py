"""The mechanical-mistake rules, semgrep-mechanical.yml.

Each reported case is a line that really shipped in a PR or a commit and was caught
only by a person; each clean case is the accepted way to write it, copied from the
project. Semgrep runs on a file at the path the line came from, as the hook and CI
run it (--disable-nosem).
Run: python3 -m unittest discover -s tools/precommit/tests -p "test_mechanical_rules.py"
"""

import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from support import PRECOMMIT, PROJECT
from test_state_writes_rule import SEMGREP, semgrep_exe

sys.path.insert(0, str(PRECOMMIT))
import run

RULES = PROJECT / "semgrep-mechanical.yml"
COMMENT = "comment-with-date-or-ticket"
SKIP = "skip-without-platform-reason"
MADE_UP = "test-makes-up-data"
RULE_IDS = (COMMENT, SKIP, MADE_UP)


def rule_ids(source, name):
    """Rule ids Semgrep reports on `source` saved as `name` in a scratch project."""
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(source, encoding="utf-8")
        r = subprocess.run(
            [
                semgrep_exe(),
                "--config",
                str(RULES),
                "--disable-nosem",
                *SEMGREP,
                name,
            ],
            cwd=tmp,
            capture_output=True,
            text=True,
            check=False,
        )
    found = {i for i in RULE_IDS if i in r.stdout}
    expected_rc = 1 if found else 0
    assert r.returncode == expected_rc, r.stdout + r.stderr
    return found


class Comments(unittest.TestCase):
    def test_a_dated_comment_in_the_clients_ini_is_reported(self):
        # report.ini line 10 as shipped in PR 24 ("This word is so in-professional")
        src = "; 报警值由管理员在软件里填；新装好时没有（2026-12-18）\n限值说明 =\n"
        for name in ("report.ini", "ci/app/report.ini"):
            with self.subTest(name):
                self.assertEqual(rule_ids(src, name), {COMMENT})

    def test_ticket_numbers_and_short_dates_in_code_comments_are_reported(self):
        # spm_report/auth.py:73 and spm_report/license.py:126 on the base branch
        for line in (
            "outer = read_json(path)  # damaged: set aside (ticket 50)\n",
            "x = 1  # 开发机：硬件 UUID；uuid.getnode() 是会变的私有网卡地址（10-31 三天换 3 次码）\n",
        ):
            with self.subTest(line):
                self.assertEqual(
                    rule_ids(line, "spm_report/auth.py"), {COMMENT}
                )

    def test_point_names_ranges_and_plain_comments_are_clean(self):
        # report.ini line 12; the Client's point BT-12-02 and its 预警 range
        ini = "; 测点示意图：把“设备编号.png”（例如 A-0002.png）放进这个文件夹，报告自动插入\n"
        self.assertEqual(rule_ids(ini, "report.ini"), set())
        code = "x = 1  # point BT-12-02, 预警 4.5–7.1\n"
        self.assertEqual(rule_ids(code, "spm_report/auth.py"), set())


class Skips(unittest.TestCase):
    def test_a_skip_on_a_missing_tool_or_file_is_reported(self):
        # tests/test_skeleton_accounts.py:343 and tests/test_handover_key.py:19 on the
        # base branch, and the Chrome skip a reviewer removed from the UI tests
        for call in (
            'self.skipTest("这台电脑装了 pyodbc")',
            'self.skipTest("没有交付文件夹")',
            'self.skipTest(f"没有 Chrome：{e}")',
        ):
            with self.subTest(call):
                src = f"def test_x(self):\n    {call}\n"
                self.assertEqual(rule_ids(src, "tests/test_x.py"), {SKIP})

    def test_a_skip_condition_that_is_not_the_platform_is_reported(self):
        # tests/test_e2e_dbswitch.py:21, tests/test_license_popup.py:20 and
        # tests/test_page_script.py:37 on the base branch
        for skip in (
            '@unittest.skipIf(sync_playwright is None, "没有 Playwright")\n',
            '@unittest.skipUnless(HAS_TK, "没有 tkinter：用 /usr/bin/python3 跑")\n',
        ):
            with self.subTest(skip):
                src = f"import unittest\n\n\n{skip}class T(unittest.TestCase):\n    pass\n"
                self.assertEqual(rule_ids(src, "tests/test_x.py"), {SKIP})
        src = "def test_x(self):\n    raise unittest.SkipTest(NO_CHROME.format(e))\n"
        self.assertEqual(rule_ids(src, "tests/test_page_script.py"), {SKIP})

    def test_a_platform_skip_is_clean(self):
        # tests/test_machine_code_mac.py:12, tests/test_tests_keep_machine_state.py:79
        src = (
            "import sys\nimport unittest\n\nimport pytest\n\n\n"
            '@unittest.skipUnless(sys.platform == "darwin", "只管 Mac")\n'
            "class T(unittest.TestCase):\n    pass\n\n\n"
            '@pytest.mark.skipif(sys.platform != "win32", reason="asks the Windows shell")\n'
            "def test_y():\n    pass\n"
        )
        self.assertEqual(rule_ids(src, "tests/test_x.py"), set())


class MadeUpData(unittest.TestCase):
    def test_hand_made_readings_machines_and_a_mock_source_are_reported(self):
        # tests/test_roundtrip.py as first written, before review
        src = (
            "def vel(value, at):\n"
            '    return Reading("P1", "驱动端", "速度 RMS", value, "mm/sec", at)\n'
            "\n\nclass Source:\n"
            '    """Two Databases; machine M-9 is only in db2."""\n\n'
            "    is_mock = True\n\n"
            "    def __init__(self):\n"
            '        self.machines = {"db1": [Machine("1", "M-1", "泵一")]}\n'
        )
        self.assertEqual(rule_ids(src, "tests/test_roundtrip.py"), {MADE_UP})

    def test_a_made_up_database_is_reported(self):
        # tests/test_rows_per_point.py:204 on the base branch
        src = (
            "db.execute(\"INSERT INTO COMPREG VALUES ('   Z-0009', '水泵')\")\n"
        )
        self.assertEqual(
            rule_ids(src, "tests/test_rows_per_point.py"), {MADE_UP}
        )

    def test_one_value_changed_in_the_recorded_export_is_clean(self):
        # tests/test_edges.py:141, the accepted way
        src = (
            "from tests import real_export\n\n"
            "real_export.one_value_changed(\n"
            '    web.STATE["source"], MACHINE, POINT, "速度 RMS", 4.8\n'
            ")\n"
        )
        self.assertEqual(rule_ids(src, "tests/test_edges.py"), set())


# spm_report/auth.py:71-75 and tests/test_handover_key.py:16-19 on the base branch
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


class OnlyNewLinesBlock(unittest.TestCase):
    """The hook's own check:mechanical command, in a git repo whose last commit
    already holds a dated comment."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.repo = Path(tmp.name)
        for name in (
            "semgrep-mechanical.yml",
            ".semgrepignore",
            "report.ini",
            "settings.example.ini",
            "ci/app/report.ini",
            "ci/app/settings.example.ini",
            "tools/precommit/tests/support.py",
        ):
            (self.repo / name).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(PROJECT / name, self.repo / name)
        self.write("spm_report/auth.py", AUTH_OLD)
        self.write("tests/test_handover_key.py", HANDOVER_OLD)
        self.git("init", "-q")
        self.git("add", ".")
        self.git(
            "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "base"
        )

    def write(self, name, text):
        path = self.repo / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    def git(self, *args):
        subprocess.run(["git", *args], cwd=self.repo, check=True)

    def hook(self, *files):
        self.git("add", "-A")
        commands, globs = run.load_config(PRECOMMIT / "package.json")
        todo = {
            key: cmd for key, cmd, _ in run.plan(commands, globs, list(files))
        }
        r = subprocess.run(
            ["sh", "-c", todo["check:mechanical"]],
            cwd=self.repo,
            env=run.tool_env(),
            capture_output=True,
            text=True,
            check=False,
        )
        return r.returncode, r.stdout + r.stderr

    def test_an_edit_beside_an_old_dated_comment_passes(self):
        self.write(
            "spm_report/auth.py",
            AUTH_OLD.replace("return outer", "return outer or {}"),
        )
        rc, out = self.hook("spm_report/auth.py")
        self.assertEqual(rc, 0, out)

    def test_a_new_dated_comment_is_blocked(self):
        line = "    x = 1  # 开发机：硬件 UUID；uuid.getnode() 是会变的私有网卡地址（10-31 三天换 3 次码）\n"
        self.write("spm_report/auth.py", AUTH_OLD + line)
        rc, out = self.hook("spm_report/auth.py")
        self.assertEqual(rc, 1, out)
        self.assertIn(COMMENT, out)

    def test_a_new_skip_in_a_test_file_is_blocked(self):
        self.write(
            "tests/test_handover_key.py",
            HANDOVER_OLD.replace("return", 'self.skipTest("没有交付文件夹")'),
        )
        rc, out = self.hook("tests/test_handover_key.py")
        self.assertEqual(rc, 1, out)
        self.assertIn(SKIP, out)

    def ci(self):
        """The check-commit.sh line for semgrep-mechanical.yml, which scans whole folders.
        In CI, HEAD is the PR's base there and the PR's changes are staged."""
        self.git("add", "-A")
        text = (PROJECT / "scripts" / "check-commit.sh").read_text(
            encoding="utf-8"
        )
        start = text.index('run "${B}semgrep" --config semgrep-mechanical.yml')
        command = text[start : text.index("\nrun ", start)].replace("\\\n", " ")
        r = subprocess.run(
            ["bash", "-c", f'B="$TOOLS_BIN/"; run() {{ "$@"; }}; {command}'],
            cwd=self.repo,
            env=run.tool_env(),
            capture_output=True,
            text=True,
            check=False,
        )
        return r.returncode, r.stdout + r.stderr

    def test_ci_blocks_a_new_skip_and_passes_old_lines(self):
        rc, out = self.ci()
        self.assertEqual(rc, 0, out)
        self.write(
            "tests/test_handover_key.py",
            HANDOVER_OLD.replace("return", 'self.skipTest("没有交付文件夹")'),
        )
        rc, out = self.ci()
        self.assertEqual(rc, 1, out)
        self.assertIn(SKIP, out)


if __name__ == "__main__":
    unittest.main()
