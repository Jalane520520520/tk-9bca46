# Coding standards

The review rules for this repo: judgement calls only. Formatting, lint, types,
import contracts, file and function size, in-place writes, dead code, the page
rules, package contents, the requirements trace and the full suite are already
enforced by the pre-commit hook (`tools/precommit/`) and CI
(`.github/workflows/checks.yml`); leave those to the tools.

Apply every rule below to each hunk of the diff, except Screens, which judges
the whole screen.

## Client wording

Every message the client reads (page text, errors, dialogs, report labels) is
professional.

- Keep the client's own words exactly as he set them:
  - 需求 #33: 「只一条最新值」「时间间隔」「时间段」 and 「请确保软件内测量结果有数据，如果测点异常、无数据，报告会显示为“...”。」
  - 需求 #6: no data shows 「...」.
  - The database page uses the Condmaster names: 「SQL 身份验证」「服务器名称或
    IP 地址」「测试数据库连接」.
- Text only we read is out of scope: `selfcheck` (sent to us),
  `tools/license_tool.py` (ours), `ci/app` (a copy made at packaging).

## Screens

Judge the screen, not the diff: what is wrong is often old and untouched beside
the new message. For each state the change adds or whose message it changes (the
page as it opens, each alarm, each refusal), reach it the way a person does and
take its picture (`bash scripts/evidence.sh STEPS.py NAME`), then judge everything
on the picture. An old problem on that screen counts like a new one. Give every box
the change reads a wrong value, and every file picker a file cut in half, one of
each type it takes. A state you did not see is a finding: name it.

1. Never show two things that contradict each other. When something cannot be
   done now (a locked account, an expired certificate), everything that still
   asks for it is gone: the instruction, the boxes, the button. The reason and
   the next step stay.
2. Say each fact once on a screen. A tip, placeholder or dialog line never
   repeats a heading, a checklist or a message. A hint nobody needs is removed.
3. Nothing breaks the layout. A message, an alarm or a pop-up never pushes the
   rows of a group apart, sits between them or covers a field: an alarm's line
   goes under the whole group (5). A value is edited in its own box.
4. Warn the moment the mistake is made, at the box where it was made. A wrong
   value or a damaged file is refused when it is typed or added. The preview, the
   printed Report or a pop-up after printing is too late: a wasted Report costs
   the Client money.
5. The same situation looks and reads the same on every page. Every alarm is a
   red box plus one red line of text under its group.
6. A change of colour, wording or format is made everywhere it shows: every
   page, dialog and window, the certificate tool (`tools/license_tool.py`)
   included, although Client wording leaves its text alone. One left behind is
   a finding.
7. Everything is readable in full: nothing is cut off, a short message stays on
   one line, a label is three or four words. The Client's own words (Client
   wording) stay as he set them, however long.

## Reading and naming

1. A failure raises a typed exception; it never returns an error value.
2. Parse at the edge, one parser per format; inside, trust the parsed value. A
   date, a limit or a connection string is read in one place, and the writer
   and reader share it.
3. No comment a reader does not need. A name says what the thing is or returns,
   unabbreviated; a surprise in our own code is fixed in the code (a rename, an
   extracted function, a test), not explained beside it. Only these survive, in
   a comment or a docstring:
   - licence headers;
   - behaviour forced by something we cannot change (Windows, Word, Condmaster's
     database, a library), proven true today;
   - lint suppressions whose rule is wrong or style-only;
   - docstrings that define a public entry point, and docstrings the program
     prints (`__doc__` as usage text);
   - links to an issue that explain a limit code cannot express.

   The hook and CI reject a new `#` line in `.py`, `.sh` and `.yml` files
   except tool pragmas and an issue link alone (`new-comment-line` in
   `semgrep-mechanical.yml`); docstrings are the reviewer's to judge.

4. A boolean reads as a question: `is_`, `has_`, `can_`.
5. State lives once; derive the rest.
6. Design **deep modules**: "a lot of behaviour behind a small interface,
   placed at a clean seam, testable through that interface". A **shallow**
   module, where "the interface is nearly as complex as the implementation", is
   a deepening candidate: see Matt's `codebase-design` skill and run
   `improve-codebase-architecture` on it.
7. Leave arguments you were handed unmutated. A default value never stands in
   for a required argument.
8. Read once and group in memory instead of a query per row.
9. Enumerations live in one module.
10. A real invariant raises; `assert` vanishes under `python -O`.
11. Keep secrets out of logs. Data sent to an outside service (tracing, an LLM
    provider) is masked first; what cannot be masked is not sent.
12. Pair colour with a second signal (text, icon or shape).

## This app

1. Page layout numbers live in `spm_report/render_layout.py`, shared by the web
   page and the PDF renderer.
2. Share, do not copy: `techniques()` in `sources/csvdump.py` and
   `sources/sql.py`; the `DbError` type and its message text
   (`friendly_error`) in `sources/sql_errors.py`, raised from `sources/sql.py`;
   item lists and helpers.
3. JSON replies go through `_json` in `web_handler.py`, not hand-written
   strings.
4. Routing and permission checks are one table, not a chain of `if` branches
   (`web.py` `_do_GET` is still a chain: new routes go in a table).
5. Values that travel together are one object. Real cases in the code today:
   the report period (`d_from`, `d_to`, `t_from`, `t_to`) passed loose to
   `web_form.py:period_limits` and `web_form.py:in_period`; `devices`, `cfg`,
   `items`, `decimals`, `thresholds` and `every` repeated in
   `render_report.py:estimate_report_pages` and `render_report.py:build_report`;
   `database`, `machine` and the time limits passed from
   `sources/sql.py:readings_in` to `sources/sql.py:_readings`.
6. Platform switches (`sys.platform`) are in one place.
7. Docs match code: the version number lives only in `spm_report/_version.py`;
   comments and the `ci/installer/SPMReport.iss` header read it, never copy
   it.
8. The legacy print path (old Word/WPS) and unreachable routes are removed
   only on the owner's say.

## Tests and commits

1. A test is named for the behaviour, goes through the public module and keeps
   its fixture beside it. Build and fix test-first with Matt's `tdd` skill.
2. Test our code, not the framework.
3. A commit does one thing and says why.
4. A red-team test a ticket names (`redteam-results/`) is copied into `tests/`
   as written and made to pass. Any change to it is stated in the PR; a gentler
   test in its place is a finding.
5. A test that replaces another keeps every case the old one checked; a case it
   drops is named in the PR.
6. A guard test ("no test in this area uses X") reads every test file in that
   area, not only the files the change touched. Reading all of `tests/` takes
   about 20 ms.
7. A security fix has a test for each way round it a reasonable attacker would
   try: remove the check, delete its key, redo it with the app's own code. The
   red-team test's one route is not enough.
8. A check or self-test of what the app shows calls the function that decides
   it; it never re-implements the decision beside it.
9. Made-up data (see `GLOSSARY.md`, Test data) is listed in the PR body under
   "Made-up cases", each with why the Live Database and the Recorded copy lack
   it.
