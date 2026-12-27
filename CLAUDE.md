## Verification checks

Do these checks in this order before you report a change to `spm_report/` as complete:

1. `bash scripts/check-commit.sh`: format, lint, sizes, suppressions, the requirements trace, Semgrep, vulture, the style-lint and package-contents tests and the 5,000-token file check
2. `bash scripts/check-push.sh`: pyright, import-linter and the full suite

Set `TOOLS_BIN` to the folder with the tools of `requirements-check.txt`, and `PYTHON` to the app's Python. To run only some tests: `bash scripts/run-suite.sh tests/test_x.py`.

After any change in `spm_report/`, run `bash scripts/sync-build-copy.sh`: `ci/app` keeps byte-identical copies for the installer, and a test compares them.

The pre-commit hook refuses any file over 5000 tokens, including one you only touched, so editing a large file means splitting it in the same change.

### About agent-browser

agent-browser lets you drive the running app from the terminal: open a page, click, and read the page back. Use it to check a change the tests cannot see, and to answer a question about a page yourself rather than asking the person you are working for. Start the app with `python tools/dev_server.py`. See `docs/agents/agent-browser.md`.

## When something breaks

| Symptom                                       | Cause                                                                                               |
| --------------------------------------------- | --------------------------------------------------------------------------------------------------- |
| `RuntimeError: 找不到可用的中文字体`          | The PDF needs a Chinese font, and Linux has none. CI runs these tests on Windows.                   |
| `test_the_build_copy_equals_the_source` fails | `ci/app` is behind `spm_report/`: run `bash scripts/sync-build-copy.sh`.                            |
| Tests refused by the licence check            | Run them through `bash scripts/run-suite.sh`: its `nolic` plugin opens the licence check for tests. |

## Agent skills

### Issue tracker

Issues and tickets live in this repo's GitHub Issues (`gh` CLI). See `docs/agents/issue-tracker.md`.

### Triage labels

The five default roles, each label named as its role (`needs-triage`, `needs-info`, `ready-for-agent`, `ready-for-human`, `wontfix`). See `docs/agents/triage-labels.md`.

### Domain docs

Single-context: `GLOSSARY.md` and `docs/adr/` at the repo root. See `docs/agents/domain.md`.
