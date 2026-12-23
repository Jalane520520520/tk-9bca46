"""scripts/pr-ready.sh says READY only when nothing is waiting for an answer, the agent:review
verdict is current and clean, and CI passed. It runs against a stand-in gh
(tests/fixtures/pr_ready_gh/gh) that answers from the files each test writes."""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FAKE_GH = ROOT / "tests" / "fixtures" / "pr_ready_gh"
LAST_COMMIT = "2026-12-22T10:00:00Z"
LATER = "2026-12-22T11:00:00Z"
PERSON = {"type": "User"}
CLEAN_VERDICT = {
    "body": "## Standards: PASS\nok\n## Spec: PASS\nok",
    "created_at": LATER,
    "user": PERSON,
}


@unittest.skipIf(
    sys.platform == "win32" or not shutil.which("jq"),
    "needs bash and jq",
)
class PrReady(unittest.TestCase):
    def setUp(self):
        self.answers = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.answers)
        self.write("last_commit.txt", LAST_COMMIT)
        self.write("checks.txt", "pass\tchecks")
        self.write("reviews.json", "[]")
        self.write("inline_comments.json", "[]")

    def write(self, name, text):
        (self.answers / name).write_text(text, encoding="utf-8")

    def comments(self, *extra):
        self.write("issue_comments.json", json.dumps([CLEAN_VERDICT, *extra]))

    def run_script(self):
        env = dict(
            os.environ,
            FAKE_GH_DIR=str(self.answers),
            PATH=f"{FAKE_GH}{os.pathsep}{os.environ['PATH']}",
        )
        return subprocess.run(
            ["bash", str(ROOT / "scripts" / "pr-ready.sh"), "93"],
            capture_output=True,
            text=True,
            env=env,
            check=False,
        )

    def test_a_clean_pull_request_is_ready(self):
        self.comments()
        result = self.run_script()
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertIn("READY to ask", result.stdout)

    def test_a_comment_answered_with_its_commit_is_ready(self):
        self.comments(
            {"body": "Fixed in 7e6e5e2.", "created_at": LATER, "user": PERSON}
        )
        self.assertEqual(self.run_script().returncode, 0)

    def test_reviews_that_cannot_be_read_are_not_none(self):
        self.comments()
        (self.answers / "reviews.json").unlink()
        result = self.run_script()
        self.assertEqual(result.returncode, 2, result.stdout)
        self.assertIn("could not read the comments", result.stdout)

    def test_a_complaint_naming_a_commit_is_unanswered(self):
        complaint = "Introduced in 7e6e5e2: this breaks the export"
        self.comments({"body": complaint, "created_at": LATER, "user": PERSON})
        result = self.run_script()
        self.assertEqual(result.returncode, 1)
        self.assertIn(complaint, result.stdout)

    def test_a_review_with_text_and_no_inline_comment_is_unanswered(self):
        self.comments()
        review = {
            "id": 1,
            "body": "Do not merge, the totals are wrong",
            "state": "COMMENTED",
            "submitted_at": LATER,
            "user": PERSON,
        }
        self.write("reviews.json", json.dumps([review]))
        result = self.run_script()
        self.assertEqual(result.returncode, 1)
        self.assertIn("the totals are wrong", result.stdout)

    def test_a_verdict_asking_for_changes_in_any_case_is_not_ready(self):
        verdict = dict(
            CLEAN_VERDICT, body="## Standards: Changes requested\nfix it"
        )
        self.write("issue_comments.json", json.dumps([verdict]))
        result = self.run_script()
        self.assertEqual(result.returncode, 1)
        self.assertIn("the review asks for changes", result.stdout)

    def test_a_comment_quoting_the_verdict_is_unanswered(self):
        quote = "About the ## Standards: PASS above: the totals are wrong"
        self.comments({"body": quote, "created_at": LATER, "user": PERSON})
        result = self.run_script()
        self.assertEqual(result.returncode, 1)
        self.assertIn("the totals are wrong", result.stdout)
