# Checks of the SPM report app: what each one is, in the order they were adopted

Run them with `bash scripts/check-commit.sh` (whole project, a few minutes) and
`bash scripts/check-push.sh` (types, import rules, the full suite). The pre-commit
hook (`tools/precommit/install.sh`) runs the commit checks on the staged files only;
nothing runs on push, since CI runs the full suite on every pull request and every
push to main. Set `TOOLS_BIN` to the folder that holds the tools of
`requirements-check.txt` (ruff, semgrep, vulture, pyright, import-linter); set
`PYTHON` to the app's Python (the one with `requirements.txt` installed).

## The order

1. **Untrack generated files** (`out/`, `.history/`). Nothing reads them from git.
2. **Format** with `ruff format` (line length 80, 4 spaces). One reformat commit, listed in
   `.git-blame-ignore-revs` so `git blame` skips it.
3. **Lint** with `ruff check` (rules in `pyproject.toml`). Findings that were already there
   carry a `# noqa: CODE` on the line; there is no file-wide ignore.
4. **Ratchets**: a number that may fall but never rise.
   - `scripts/check_sizes.py`: 500 lines per file, 50 per function, with
     `sizes_baseline.json` for the old offenders.
   - `scripts/check_suppressions.py`: the count of `# noqa`, `# pyright: ignore`,
     `# type: ignore` and `# nosemgrep` comments in `spm_report/`, per kind, against
     `suppressions_baseline.json`. Each kind has its own count: a total that falls does not pay for a
     kind that rises. A kind above its baseline fails; a kind below it fails too until the
     baseline is lowered; a baseline that raises a kind over the committed one fails.
   - `scripts/check_requirements_trace.py`: every `done` item in `需求.json` has a check
     (`requirements_trace_baseline.json` lists the old ones without).
5. **Rules ruff cannot state**: `semgrep-rules.yml` (no write in place, always run with
   `--disable-nosem`), `vulture` (dead code), `.importlinter` (the layers: renderers are
   pure, sources are a leaf, the web layer never imports the driver and reaches sources
   only through `spm_report.sources`).
6. **Types** with `pyright` (`check-push.sh`).
7. **The suite** (`scripts/run-suite.sh`): every test under `pyproject.toml` `testpaths`,
   with no ignore or deselect list; `tests/test_suite_script.py` fails if one comes back
   or if a package the tests import is not pinned. The hook's own tests
   (`tools/precommit/tests`) need the checking tools' Python and run in their own CI step.

## The scripts

| Script                   | What it does                                                                                                                                                                                                                                    |
| ------------------------ | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `check-commit.sh`        | Format, lint, sizes, suppressions, version raise, requirements trace, Semgrep, vulture, style and package tests, the 5,000-token file check. Runs every check, exits 1 if any failed.                                                           |
| `check-push.sh`          | pyright, import-linter, then `run-suite.sh`.                                                                                                                                                                                                    |
| `run-suite.sh`           | The full suite with the test-only plugins in `pytest_plugins/` (`netguard`: no non-loopback connection; `nolic`: opens the start-up licence gate for tests; `requireui`: a missing browser or tkinter is a failure when `REQUIRE_UI` names it). |
| `reapply.sh`             | Repeats the mechanical set-up (format, safe fixes, `--add-noqa`, both baselines, build copy) on code merged from older branches. Run it on a clean tree, commit the result as one commit, add the commit to `.git-blame-ignore-revs`.           |
| `sync-build-copy.sh`     | Copies the package and its helper files into `ci/app`, which the installer build reads. Run it after any change in `spm_report/`.                                                                                                               |
| `check_version_raise.py` | A change to `spm_report/`, `ci/app/` or `ci/installer/` raises the version in `spm_report/_version.py` above HEAD's (in CI the PR's base) and has a `CHANGELOG.md` heading for it. Run by `check-commit.sh`.                                    |
| `tag-release.sh`         | After a merge that raised the version: tags the version on `origin/main` as `vX.Y.Z` and pushes the tag. `bash scripts/tag-release.sh dabb3b6` tags 1.14.0.                                                                                     |
| `check_github_copy.py`   | Compares the shared check files with a checkout of the GitHub repo.                                                                                                                                                                             |
