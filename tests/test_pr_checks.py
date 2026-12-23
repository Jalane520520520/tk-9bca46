"""The two checks that guard the agent factory (retro 12-22): a PR description must carry real
evidence (scripts/check_pr_evidence.py), and a ticket may only name files that are in the repo
(scripts/check_ticket_paths.py). Fixtures are real descriptions, copied unedited."""

import importlib.util
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BODIES = ROOT / "tests" / "fixtures" / "pr_bodies_2026-12-22"


def load(name):
    spec = importlib.util.spec_from_file_location(
        name, ROOT / "scripts" / f"{name}.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


evidence = load("check_pr_evidence")
ticket_paths = load("check_ticket_paths")


def body(name):
    return (BODIES / name).read_text(encoding="utf-8")


class PrEvidence(unittest.TestCase):
    def test_before_and_after_pictures_pass(self):
        self.assertEqual(evidence.problems(body("pr46.md")), [])

    def test_an_after_picture_alone_fails(self):
        self.assertTrue(evidence.problems(body("pr92.md")))

    def test_commands_without_a_no_screen_reason_fail(self):
        self.assertTrue(evidence.problems(body("pr91.md")))

    def test_commands_with_a_no_screen_reason_pass(self):
        text = (
            body("pr91.md")
            + "\nNo screen: the app refuses the request before any page is drawn.\n"
        )
        self.assertEqual(evidence.problems(text), [])

    def test_one_picture_pasted_twice_fails(self):
        picture = "![after](https://github.com/user-attachments/assets/1)\n"
        self.assertTrue(evidence.problems(picture + picture))

    def test_one_picture_named_before_and_after_fails(self):
        url = "https://github.com/user-attachments/assets/1"
        text = f'![before]({url})\n<img alt="after" src="{url}">\n'
        self.assertTrue(evidence.problems(text))

    def test_a_no_screen_hint_in_a_hidden_comment_fails(self):
        text = "<!-- No screen: why -->\n```\n$ pytest\n1 passed\n```\n"
        self.assertTrue(evidence.problems(text))

    def test_a_no_screen_line_inside_the_output_block_fails(self):
        text = "```\nNo screen: why\n1 passed\n```\n"
        self.assertTrue(evidence.problems(text))

    def test_pictures_in_single_quoted_html_pass(self):
        url = "https://github.com/user-attachments/assets/"
        text = f"<img src='{url}1'>\n<img src='{url}2'>\n"
        self.assertEqual(evidence.problems(text), [])


class TicketPaths(unittest.TestCase):
    def test_the_red_team_test_a_ticket_names_is_in_the_repo(self):
        text = body("issue82.md")
        named = "redteam-results/claude-50636669643/tests/test_db_password_recoverable.py"
        self.assertIn(named, ticket_paths.candidate_paths(text))
        self.assertEqual(ticket_paths.missing_paths(text), [])

    def test_a_path_that_is_not_in_the_repo_is_reported(self):
        text = body("issue82.md").replace(
            "test_db_password_recoverable", "test_db_password_gone"
        )
        self.assertEqual(
            ticket_paths.missing_paths(text),
            [
                "redteam-results/claude-50636669643/tests/test_db_password_gone.py"
            ],
        )

    def test_only_red_team_paths_are_checked(self):
        text = (
            "`agent:implement` `/tmp/evidence/after.png` `https://github.com/a/b`"
            " `scripts/new_tool.py` `spm_report/web.py:120` `LR/HR`"
        )
        self.assertEqual(ticket_paths.candidate_paths(text), [])

    def test_a_place_inside_the_file_is_dropped(self):
        text = (
            "`redteam-results/a/test_x.py::TestY` `redteam-results/a/b.md:12`"
        )
        self.assertEqual(
            ticket_paths.candidate_paths(text),
            ["redteam-results/a/test_x.py", "redteam-results/a/b.md"],
        )
