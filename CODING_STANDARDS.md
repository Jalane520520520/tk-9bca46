# Coding standards

The review rules for this repo: judgement calls only. Formatting, lint, types,
import contracts, file and function size, in-place writes, dead code, the page
rules, package contents, the requirements trace and the full suite are already
enforced by the hooks (`tools/precommit/`, `scripts/check-push.sh`) and CI
(`.github/workflows/checks.yml`); leave those to the tools.

Apply every rule below to each hunk of the diff.

## Client wording

Every message the client reads (page text, errors, dialogs, report labels):

- Write the result first with 「无法 / 未能 / 失败 / 未找到」, then the reason,
  then 「请…」.
- Write formal words in place of the spoken ones 「没 / 打不开 / 连不上 / 读不到
  / 一般 / 他会发来」.
- Keep the client's own words exactly as he set them:
  - 需求 #33: 「只一条最新值」「时间间隔」「时间段」 and 「请确保软件内测量结果有数据，如果测点异常、无数据，报告会显示为“...”。」
  - 需求 #6: no data shows 「...」.
  - The database page uses the Condmaster names: 「SQL 身份验证」「服务器名称或
    IP 地址」「测试数据库连接」.
- Text only we read is out of scope: `selfcheck` (sent to us),
  `tools/license_tool.py` (ours), `ci/app` (a copy made at packaging).

## Reading and naming

1. A failure raises a typed exception; it never returns an error value.
2. Parse at the edge, one parser per format; inside, trust the parsed value. A
   date, a limit or a connection string is read in one place, and the writer
   and reader share it.
3. A comment says why, not what. A name says what the thing is or returns,
   unabbreviated.
4. A boolean reads as a question: `is_`, `has_`, `can_`.
5. State lives once; derive the rest.
6. Prefer composition to a configuration flag and a pure function to a method
   with side effects; split a module that has a second reason to change.
7. Leave arguments you were handed unmutated. A default value never stands in
   for a required argument.
8. Read once and group in memory instead of a query per row. Anything that can
   grow is paginated.
9. Enumerations live in one module.
10. A real invariant raises; `assert` vanishes under `python -O`.
11. Keep secrets out of logs. Debounce what fires on every keystroke.
12. Pair colour with a second signal (text, icon or shape).

## This app

1. Page layout numbers live in `spm_report/render_layout.py`, shared by the web
   page and the PDF renderer.
2. Share, do not copy: `techniques()` in `sources/csvdump.py` and
   `sources/sql.py`, `DbError` construction in `sources/sql.py`, item lists and
   helpers.
3. JSON replies go through `_json` in `web_handler.py`, not hand-written
   strings.
4. Routing and permission checks are one table, not a chain of `if` branches
   (`web.py` `_do_GET` is still a chain: new routes go in a table).
5. Values that travel together are one object, for example a `ReportRequest`.
6. Platform switches (`sys.platform`) are in one place.
7. Docs match code: the version number lives only in `spm_report/_version.py`;
   comments and the `.iss` header read it, never copy it.
8. The legacy print path (old Word/WPS) and unreachable routes are removed
   only on the owner's say.

## Tests and commits

1. A test is named for the behaviour, goes through the public module, keeps its
   fixture beside it, and is written before the fix.
2. Test our code, not the framework. Mock only what we do not own.
3. A commit does one thing and says why.
