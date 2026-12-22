"""Example for scripts/evidence.sh: a wrong password on the login page.

    bash scripts/evidence.sh tools/evidence/example_steps.py

Copy it, change the steps to what a person does to see your change, and end on the
page that shows it. For a change with no screen of its own (a refusal, a limit),
end on the page where a person would meet the result."""


def steps(shot):
    shot.log_in("admin", "not-the-password")
