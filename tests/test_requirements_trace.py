"""Every requirement marked done in 需求.json has a check recorded (standards row 7.1).

Old faults live in scripts/requirements_trace_baseline.json, which can only shrink.
"""

import json
import pathlib
import subprocess
import sys
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "check_requirements_trace.py"
BASELINE = ROOT / "scripts" / "requirements_trace_baseline.json"
# The done items with no check on 2026-12-18. Tickets 41-43 empty the list.
TODAY = {"26", "27", "28", "29", "30", "31", "32", "33", "35", "36", "41"}

CHECK = [{"layer": "程序", "do": "出一份报告", "expect": "报告出来"}]


def item(n, status, checks=None):
    found = {"n": n, "kind": "需求", "text": "x", "status": status}
    if checks is not None:
        found["checks"] = checks
    return found


def run(items, baseline=None, side=None):
    with tempfile.TemporaryDirectory() as tmp:
        req = pathlib.Path(tmp) / "需求.json"
        req.write_text(
            json.dumps({"items": items}, ensure_ascii=False), encoding="utf-8"
        )
        if side is not None:
            (pathlib.Path(tmp) / "需求_checks.json").write_text(
                json.dumps(side, ensure_ascii=False), encoding="utf-8"
            )
        args = [sys.executable, str(SCRIPT), str(req)]
        if baseline is not None:
            base = pathlib.Path(tmp) / "baseline.json"
            base.write_text(json.dumps(baseline), encoding="utf-8")
            args += ["--baseline", str(base)]
        r = subprocess.run(args, capture_output=True, text=True, check=False)
    return r.returncode, r.stdout + r.stderr


class RequirementsTraceTest(unittest.TestCase):
    def test_done_with_checks_passes(self):
        rc, out = run([item("1", "done", CHECK)])
        self.assertEqual(rc, 0, out)

    def test_done_with_empty_checks_fails_and_names_it(self):
        rc, out = run([item("1", "done", CHECK), item("2", "done", [])])
        self.assertEqual(rc, 1)
        self.assertIn("2", out)
        self.assertIn("no check", out)

    def test_done_with_no_checks_field_fails(self):
        rc, out = run([item("7", "done")])
        self.assertEqual(rc, 1)
        self.assertIn("7", out)

    def test_a_check_in_the_side_file_counts(self):
        rc, out = run([item("4", "done")], side={"4": CHECK})
        self.assertEqual(rc, 0, out)

    def test_an_empty_list_in_the_side_file_is_no_check(self):
        rc, out = run([item("4", "done")], side={"4": []})
        self.assertEqual(rc, 1)
        self.assertIn("4: done but no check", out)

    def test_a_side_file_entry_for_an_unknown_number_fails(self):
        rc, out = run([item("4", "done", CHECK)], side={"40": CHECK})
        self.assertEqual(rc, 1)
        self.assertIn("40: in 需求_checks.json but not in 需求.json", out)

    def test_a_side_file_check_empties_the_baseline_entry(self):
        rc, out = run([item("5", "done")], baseline=["5"], side={"5": CHECK})
        self.assertEqual(rc, 1)
        self.assertIn("remove 5", out)

    def test_open_and_dropped_items_need_no_check(self):
        rc, out = run([item("1", "open"), item("2", "dropped", [])])
        self.assertEqual(rc, 0, out)

    def test_baseline_entry_is_allowed(self):
        rc, out = run([item("5", "done", [])], baseline=["5"])
        self.assertEqual(rc, 0, out)

    def test_baseline_entry_that_now_has_a_check_must_be_removed(self):
        rc, out = run([item("5", "done", CHECK)], baseline=["5"])
        self.assertEqual(rc, 1)
        self.assertIn("remove 5", out)

    def test_baseline_entry_for_an_item_not_done_must_be_removed(self):
        rc, out = run([item("5", "open", [])], baseline=["5"])
        self.assertEqual(rc, 1)
        self.assertIn("remove 5", out)

    def test_project_requirements_pass_with_their_baseline(self):
        rc, out = run_project()
        self.assertEqual(rc, 0, out)

    def test_baseline_only_shrinks(self):
        listed = set(json.loads(BASELINE.read_text(encoding="utf-8")))
        added = sorted(listed - TODAY, key=int)
        self.assertEqual(
            added, [], "the baseline can only shrink; add a check instead"
        )


class CommittedBaselineTest(unittest.TestCase):
    """The script itself refuses a baseline entry the committed baseline lacks."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = pathlib.Path(tmp.name)
        self.env = {
            "GIT_CONFIG_GLOBAL": "/dev/null",
            "GIT_CONFIG_NOSYSTEM": "1",
            "PATH": "/usr/bin:/bin:/usr/local/bin:/opt/homebrew/bin",
        }
        self.git("init", "-q")
        self.req = self.dir / "需求.json"
        self.req.write_text(
            json.dumps(
                {"items": [item("5", "done", []), item("6", "done", [])]}
            ),
            encoding="utf-8",
        )
        self.base = self.dir / "baseline.json"
        self.base.write_text(json.dumps(["5"]), encoding="utf-8")
        self.git("add", ".")
        self.git(
            "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "b"
        )

    def git(self, *args):
        subprocess.run(
            ["git", *args],
            cwd=self.dir,
            env=self.env,
            check=True,
            capture_output=True,
        )

    def check(self):
        r = subprocess.run(
            [
                sys.executable,
                str(SCRIPT),
                str(self.req),
                "--baseline",
                str(self.base),
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        return r.returncode, r.stdout + r.stderr

    def test_an_entry_added_to_the_baseline_is_refused(self):
        self.base.write_text(json.dumps(["5", "6"]), encoding="utf-8")
        rc, out = self.check()
        self.assertEqual(rc, 1, out)
        self.assertIn("6: added to the baseline", out)

    def test_the_committed_baseline_still_passes(self):
        self.req.write_text(
            json.dumps({"items": [item("5", "done", [])]}), encoding="utf-8"
        )
        rc, out = self.check()
        self.assertEqual(rc, 0, out)


def run_project():
    r = subprocess.run(
        [
            sys.executable,
            str(SCRIPT),
            str(ROOT / "需求.json"),
            "--baseline",
            str(BASELINE),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    return r.returncode, r.stdout + r.stderr


if __name__ == "__main__":
    unittest.main()
