"""Ticket 46: what the lint settings and the CI workflow promise.

Read from the files themselves, so the Windows job (which has no checking
tools) runs them too.
"""

import pathlib
import re
import tomllib

ROOT = pathlib.Path(__file__).resolve().parents[1]
WORKFLOW = ROOT / ".github" / "workflows" / "checks.yml"

RUFF_DEFAULT_GROUPS = ("E4", "E7", "E9", "F")


def ruff_select() -> list[str]:
    config = tomllib.loads((ROOT / "pyproject.toml").read_text("utf-8"))
    return config["tool"]["ruff"]["lint"]["select"]


def jobs() -> dict[str, str]:
    """Job name -> its text, cut at the two-space-indented names under jobs:."""
    text = WORKFLOW.read_text("utf-8")
    body = text.split("\njobs:\n", 1)[1]
    parts = re.split(r"(?m)^  ([a-z][\w-]*):\s*$", body)
    return dict(zip(parts[1::2], parts[2::2], strict=True))


def runs_whole_suite(job_text: str) -> bool:
    """True when a step starts the full suite: run-suite.sh with no file
    names after it, or pytest pointed at the tests folder or nothing."""
    for line in job_text.splitlines():
        code = line.split("#", 1)[0].strip()
        if re.search(r"run-suite\.sh\s*$", code):
            return True
        if re.search(r"pytest\b[^|;&]*\s(tests/?|\.)\s*$", code):
            return True
    return False


def test_ruff_selects_the_full_default_groups():
    select = ruff_select()
    for group in RUFF_DEFAULT_GROUPS:
        assert group in select, f"{group} is not in ruff lint select"


def test_the_full_suite_runs_on_windows():
    all_jobs = jobs()
    assert "windows" in all_jobs
    assert "windows-" in all_jobs["windows"].split("runs-on:")[1].split("\n")[0]
    assert runs_whole_suite(all_jobs["windows"])


def test_the_full_suite_runs_on_no_linux_job():
    linux_jobs = {
        name: text
        for name, text in jobs().items()
        if "ubuntu-" in text.split("runs-on:")[1].split("\n")[0]
    }
    # Ticket 52 moved the browser checks into the Windows job (Edge), so the
    # only Linux job left is "linux".
    assert "linux" in linux_jobs
    for name, text in linux_jobs.items():
        assert not runs_whole_suite(text), f"job {name} runs the full suite"
