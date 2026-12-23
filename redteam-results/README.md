# Red-team results

What the red-team runs of ticket 60 found, kept exactly as each run wrote it. Tickets name these
files by path; the implement workflow stops a run whose ticket names a path that is not here.

| Folder | Run | Branch with the full run |
|---|---|---|
| `claude-50636669643/` | Claude red team, 12-20 | `redteam-1220` |
| `verify-50785950986/` | check of Shannon's leads, 12-21 | `verify-1221` |
| `shannon-50736531722/` | Shannon, 12-21 (findings only) | `shannon-1220` |

Only the tests, the reports and the findings are here. The transcripts and raw logs (up to 760 KB
each) stay on those branches, because the repo refuses files over 5,000 tokens.

## Moving a red-team test into the suite

A ticket that names a test here means: copy it into `tests/` as written, so it drives the real app
the same way, and make it pass. If it has to change (a fixture name, an import), say what changed
and why in the PR. A gentler test in its place can hide that the original still fails (PR 91).

These tests are not part of the suite: `pytest` collects only `tests/`, and a test here may still be
red on purpose.
