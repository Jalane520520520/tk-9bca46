"""Ticket 46: what the lint settings and the CI workflow promise.

Read from the files themselves, so the Windows job (which has no checking
tools) runs them too.
"""

import ast
import pathlib
import re
import tomllib

ROOT = pathlib.Path(__file__).resolve().parents[1]
WORKFLOW = ROOT / ".github" / "workflows" / "checks.yml"

RUFF_DEFAULT_GROUPS = ("E4", "E7", "E9", "F")
RUN_SUITE_OPTIONS_ONLY = r"(?m)run-suite\.sh(\s+-\S+)*\s*$"


def ruff_select() -> list[str]:
    config = tomllib.loads((ROOT / "pyproject.toml").read_text("utf-8"))
    return config["tool"]["ruff"]["lint"]["select"]


def jobs() -> dict[str, str]:
    """Job name -> its text, cut at the two-space-indented names under jobs:."""
    text = WORKFLOW.read_text("utf-8")
    body = text.split("\njobs:\n", 1)[1]
    parts = re.split(r"(?m)^  ([a-z][\w-]*):\s*$", body)
    return dict(zip(parts[1::2], parts[2::2], strict=True))


def runner(job_text: str) -> str:
    """The job's `runs-on:` value, e.g. `ubuntu-24.04`."""
    return re.search(r"^\s+runs-on:\s*(.+)", job_text, flags=re.M).group(1)


def runs_whole_suite(job_text: str) -> bool:
    """True when a step starts the full suite: run-suite.sh with no file
    names after it (options such as -vv or --timeout=300 are fine), or pytest
    pointed at the tests folder or nothing."""
    for line in job_text.splitlines():
        code = line.split("#", 1)[0].strip()
        if re.search(RUN_SUITE_OPTIONS_ONLY, code):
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
    assert "windows-latest" in runner(all_jobs["windows"])
    assert runs_whole_suite(all_jobs["windows"])


def test_the_full_suite_runs_on_no_linux_job():
    linux_jobs = {
        name: text
        for name, text in jobs().items()
        if "ubuntu-24.04" in runner(text)
    }
    # Ticket 52 moved the browser checks into the Windows job (Edge), so the
    # only Linux job left is "linux".
    assert "linux" in linux_jobs
    for name, text in linux_jobs.items():
        assert not runs_whole_suite(text), f"job {name} runs the full suite"


def test_run_suite_with_options_is_the_whole_suite_and_with_a_file_is_not():
    assert runs_whole_suite("run: bash scripts/run-suite.sh")
    assert runs_whole_suite(
        "run: bash scripts/run-suite.sh -vv --timeout=300 --timeout-method=thread"
    )
    assert not runs_whole_suite(
        "run: bash scripts/run-suite.sh tests/test_a.py"
    )
    assert not runs_whole_suite(
        "run: bash scripts/run-suite.sh -vv tests/test_a.py"
    )


SHIP_MAC_TESTS = "tests/test_ship_mac.py"


def linux_job_commands() -> list[str]:
    """The command lines of the Linux job, comments cut off."""
    return [
        line.split("#", 1)[0].strip() for line in jobs()["linux"].splitlines()
    ]


def test_the_linux_job_runs_the_ship_mac_tests():
    # ship_mac.py is a Mac-only tool, so its tests are skipped on Windows (see below);
    # Linux has the commands they start (sleep, true, ps) and process groups.
    runs = [
        c
        for c in linux_job_commands()
        if re.search(r"\bpytest\b", c) and SHIP_MAC_TESTS in c
    ]
    assert runs, f"no step of the linux job runs {SHIP_MAC_TESTS}"
    assert not any("--deselect" in c or "--ignore" in c for c in runs)


def test_the_ship_mac_tests_are_kept_off_windows_by_one_file_level_mark():
    text = (ROOT / SHIP_MAC_TESTS).read_text("utf-8")
    marks = [
        node
        for node in ast.parse(text).body
        if isinstance(node, ast.Assign)
        and any(getattr(t, "id", "") == "pytestmark" for t in node.targets)
    ]
    assert len(marks) == 1
    mark = ast.get_source_segment(text, marks[0])
    assert "skipif" in mark and "win32" in mark
    rest = text.replace(mark, "")
    for other in ("skip", "xfail", "deselect"):
        assert other not in rest, f"{other} besides the one mark"


def test_the_server_tests_do_not_depend_on_the_mac_tool():
    # They run on Windows, where the mark above keeps tools/ship_mac.py's tests out.
    text = (ROOT / "tests/test_ship_to_server.py").read_text("utf-8")
    assert "ship_mac" not in text


def test_the_windows_parts_are_all_run():
    # Ticket 61: the suite runs as N parallel parts (--shard=I/N); each part 1..N is a job.
    job = jobs()["windows"]
    assert '--shard="$SHARD"' in job
    count = int(re.search(r"SHARD: \$\{\{ matrix\.shard \}\}/(\d+)", job)[1])
    listed = re.search(r"shard:\s*\[([^\]]*)\]", job)[1]
    assert [int(x) for x in listed.split(",")] == list(range(1, count + 1))
