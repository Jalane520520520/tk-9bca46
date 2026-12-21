"""TEST-ONLY plugin (load with -p shard). Not part of the app.

CI runs the Windows suite as N parallel jobs (ticket 61). `--shard=I/N` keeps the tests
of job I and deselects the rest; every job collects the same tests, so each test lands
in exactly one job and none drops out. A test class moves as one, so its set-up (a
browser, a server) runs once, as in a serial run; plain test functions move with their
file.

Groups are dealt out by measured seconds (scripts/test_seconds.json, from a real CI run,
keyed "file::Class" or "file"): slowest first, each to the job with the least time so
far. A group missing from the table counts as NEW_GROUP_SECONDS; `--durations=20` in CI
shows when a new test is slow.
"""

import json
from pathlib import Path

import pytest

NEW_GROUP_SECONDS = 1.0
TABLE = Path(__file__).resolve().parents[1] / "test_seconds.json"


def pytest_addoption(parser):
    parser.addoption("--shard", help="I/N: run job I of N (1-based)")
    parser.addoption(
        "--shard-seconds",
        default=str(TABLE),
        help="JSON of test group -> measured seconds",
    )


def _job(text):
    try:
        number, count = (int(x) for x in text.split("/"))
    except ValueError:
        raise pytest.UsageError(f"--shard={text}: expected I/N") from None
    if not 1 <= number <= count:
        raise pytest.UsageError(f"--shard={text}: I must be 1 to N")
    return number - 1, count


def _group(item):
    parts = item.nodeid.split("::")
    return "::".join(parts[:2]) if len(parts) > 2 else parts[0]


def deal(seconds_by_group, count):
    """Each group to one of `count` jobs, slowest first, to the least loaded job."""
    loads = [0.0] * count
    job_of = {}
    for group in sorted(
        seconds_by_group, key=lambda g: (-seconds_by_group[g], g)
    ):
        job = loads.index(min(loads))
        job_of[group] = job
        loads[job] += seconds_by_group[group]
    return job_of


@pytest.hookimpl(trylast=True)
def pytest_collection_modifyitems(config, items):
    text = config.getoption("--shard")
    if not text:
        return
    mine, count = _job(text)
    path = Path(config.getoption("--shard-seconds"))
    table = json.loads(path.read_text("utf-8"))
    groups = {_group(item) for item in items}
    job_of = deal(
        {g: float(table.get(g, NEW_GROUP_SECONDS)) for g in groups}, count
    )
    keep = [item for item in items if job_of[_group(item)] == mine]
    dropped = [item for item in items if job_of[_group(item)] != mine]
    if dropped:
        config.hook.pytest_deselected(items=dropped)
    items[:] = keep
