---
name: verify-spm
description: Launch and drive the SPM 振动测量报告 web app (sign-in, report form, Word/PDF reports, 常用报告, account and database admin pages) in a browser with agent-browser, and capture proof. Use to check that a change works the way a person uses the app, to answer a question about a page yourself, or to collect PR evidence for a change the tests cannot see.
---

# Verify the SPM report app

The app is a local web server (`spm_report/web.py`). A person opens it in a browser, signs in, ticks machines, and gets a Word or PDF vibration report. On site it reads 方总's Condmaster SQL Server. For verification it reads one of two sources, through `tests/live_app.py`, the same harness the tests use:
- by default, the recorded Database export in `tests/real_export.py`;
- with `--sql`, a local SQL Server 2019 holding that same export (see SQL Server below).

Run every command from the repo root. Set `PYTHON` to the app's Python (the one with `requirements.txt` installed), as for `scripts/run-suite.sh`.

## Launch

```bash
RUN=$(date +%Y%m%d-%H%M%S)
bash .agents/skills/verify-spm/scripts/launch.sh "$RUN"          # recorded export
bash .agents/skills/verify-spm/scripts/launch.sh "$RUN" --sql    # local SQL Server (run sql_up.py first)
```

It starts `scripts/serve.py`, which is `tools/dev_server.py` plus a clean stop, a state file and a test vendor key. Each run gets:

- its own free port (no fixed port, so runs can go side by side);
- a fresh temporary data folder (users, settings, 常用报告, login counts, output folder), deleted at cleanup;
- two accounts, `admin` (Admin) and `op` (Operator), both with the password in `tests/live_app.py` (`PASSWORD`, also in `state.json`);
- the licence check opened (as `scripts/run-suite.sh` does for tests);
- its own test vendor key (`test_vendor_key.pem` in the evidence folder), the only key the app trusts in this run. See Reset certificates.

Ready means the script printed `ready: run=… evidence=…`. It waits for `/ping` to answer `SPMReport-running`, after the accounts exist. It prints `state.json`: `url`, `port`, `pid`, `data_dir`, `commit`, `machine` (this PC's machine code), `source`. It exits 1 with the server log if the app does not come up in 60 s.

Then point agent-browser at this run, once per shell:

```bash
export AGENT_BROWSER_SESSION="verify-spm-$RUN"
URL=$(python3 -c 'import json,sys;print(json.load(open(sys.argv[1]))["url"])' "verify-evidence/$RUN/state.json")
```

`agent-browser` is a global npm CLI. If `doctor.sh` says it is missing: `npm install -g agent-browser && agent-browser install`. On Linux, Chinese text needs a Chinese font (`scripts/agent-setup.sh` installs one in the agent workflows).

## Doctor

```bash
bash .agents/skills/verify-spm/scripts/doctor.sh "$RUN"
```

Read-only. Exit 0 only when all hold: the recorded pid is alive and is this run's `serve.py`, that pid owns the port, `/ping` answers, the app runs the commit checked out now, `admin` signs in, `agent-browser` is installed. Run it before the first drive, and again after any drive that failed or looked odd. A `build` failure means you changed commits after launch: clean up and launch again. The app loads `spm_report/` once at launch, so an edit after launch is not in the running app either; doctor notes uncommitted edits but cannot tell when they were made.

## Drive

Use `agent-browser`, one command per user action, against `$URL`. `docs/agents/agent-browser.md` covers the commands. Read the DOM for a yes or no (`get text`, `get count`, `is checked`, `eval`), and take screenshots for evidence.

Sign in first. Every page except the login page needs it:

```bash
agent-browser open "$URL/"
agent-browser fill 'input[name=user]' admin
agent-browser fill 'input[name=password]' "$(python3 -c 'import json,sys;print(json.load(open(sys.argv[1]))["password"])' "verify-evidence/$RUN/state.json")"
agent-browser press Enter
agent-browser get text '#s_m'          # 已选 3 台: signed in, main page loaded
```

Stable handles on the main page: `input[name=machine]`, `input[name=period]`, `input[name=item]`, `input[name=fmt]` (`docx`/`pdf`), `#gobtn` (生成报告), `#prbtn` (打印), `#preview`, `#done` (the result line; class `done ok` or `done err`), `#done a[download]` (the report link; a bare `a[download]` matches 演示报告 first), `#printstatus` (打印's answer, also class `done`, so read both by id), `#qs` (常用报告 cards; their answers come as a toast in `.snack b`). Routes are in `spm_report/web_routes.py`. The feature map in `features/` has one recipe per feature.

The preview and the 常用报告 answer late. Poll the element until it changes rather than sleeping a fixed time. Click radios (`check` does not fire the page's handler), and do not use `button:has-text(...)`: agent-browser does not support it, and `is enabled` on it answers `true`. `features/README.md` lists these driving rules.

Never press 保存 on `/db`. It writes the repo's real `settings.ini`, outside the run's data folder.

## Reset certificates

`/forgot` resets the Admin password with a `重设管理员.lic` signed by the vendor. A run trusts only its own test key, as `tests/test_reset_cert_page.py` does, so the whole flow can be driven. The real vendor key (`~/.ssh/spm_license_ed25519`, or `SPM_LICENSE_KEY`) is never read.

```bash
"$PYTHON" .agents/skills/verify-spm/scripts/issue_cert.py "$RUN"                                  # valid, this PC, 30 days
"$PYTHON" .agents/skills/verify-spm/scripts/issue_cert.py "$RUN" --expired --name expired.lic    # 该重设证书已过期…
"$PYTHON" .agents/skills/verify-spm/scripts/issue_cert.py "$RUN" --other-pc --name otherpc.lic  # 该证书与本机不匹配…
"$PYTHON" .agents/skills/verify-spm/scripts/issue_cert.py "$RUN" --not-reset --name notreset.lic # 该文件不是重设证书…
```

Each prints the file's path. Upload it with `agent-browser upload 'input[name=cert]' <path>` (recipe in `features/sign-in.md`). A valid certificate works once. The second use gives `该重设证书已使用…`.

## SQL Server

`scripts/sql_up.py` runs Microsoft's SQL Server 2019 (方总's site runs 2019 Express) in the colima VM `verify-spm`. The container is `verify-spm-sql`, listening on 127.0.0.1:1433 only. It builds database BONM from the recorded export, with the same tables as Condmaster, and creates the read-only login `spm_reader`. It leaves the server running and reuses it next time. The logins are in `verify-evidence/sqlserver.env` (gitignored).

```bash
"$PYTHON" .agents/skills/verify-spm/scripts/sql_up.py              # start or reuse; --rebuild reloads BONM
bash .agents/skills/verify-spm/scripts/launch.sh "$RUN" --sql      # the app reads it as spm_reader
```

With `--sql` the app goes through its own SQL code (`spm_report/sources/sql.py`, `queries.sql`, ODBC Driver 18), and `/db` 测试数据库连接 to `127.0.0.1` with `spm_reader` answers `连接成功，1 个库`.

Once per Mac:
- `brew install colima docker unixodbc`;
- Microsoft's ODBC Driver 18 (`msodbcsql18`). Homebrew refuses it while the Xcode Command Line Tools are old. This Mac has it unpacked from Homebrew's verified download into `~/.local/msodbcsql18` and registered with `/opt/homebrew/bin/odbcinst -i -d -f ~/.local/msodbcsql18/odbcinst.ini`. `pyodbc.drivers()` must list `ODBC Driver 18 for SQL Server`.

When `docker pull` crawls (Microsoft's download host gave 0.2 MB/s per connection here), use `scripts/pull_sql_image.sh`. It downloads the layers with 16 connections each, checks every sha256, and loads them into the VM. Both licences (SQL Server Developer and ODBC 18) were accepted by the owner on 12-28.

Stop it with `docker stop verify-spm-sql` (`DOCKER_HOST=unix://$HOME/.colima/verify-spm/docker.sock`) or `colima stop verify-spm`. Never touch the colima profile `default`.

## Printing (Windows)

The app prints only on Windows (`spm_report/pdf_print.py`). `.github/workflows/verify-print.yml` runs on a GitHub Windows machine. It adds a printer `SPM Verify PDF` (driver "Microsoft Print To PDF", port the file `C:\spm\printed.pdf`), and `scripts/print_check.py` drives the page in Edge: it signs in, picks that printer in 打印机, clicks 打印, and waits for `#printstatus`. It passes only when the printer wrote the file and its page count equals the `已打印 N 页` the app showed. The run uploads the screenshot and `printed.pdf` as the artifact `verify-print` (never the test key). First pass, 12-28: `已打印 4 页（3 台设备）`, and the printer wrote a 4-page PDF of the report. The runner's PDF printer uses US Letter paper, and the app fits the page to the printer's paper. It runs on every pull request that touches printing or this skill's scripts, and by hand with `gh workflow run verify-print.yml`.

## Evidence

Everything for one run goes in `verify-evidence/$RUN/` (gitignored, kept by cleanup):

- `server.log`: the app's own output;
- screenshots: `agent-browser screenshot "verify-evidence/$RUN/<feature>-<step>.png"`;
- the DOM answers you relied on: `agent-browser get text '#done' | tee -a "verify-evidence/$RUN/<feature>.txt"`;
- produced files: download them before cleanup with the browser's own session (`curl -s --noproxy '*' -b "$(agent-browser cookies | paste -sd';' -)" "$URL$href" -o "verify-evidence/$RUN/…"`) or copy them out of the output folder. The output folder is inside the app's temporary data folder, which cleanup deletes.

Proof standards:

- Go through the page the way a person does. Do not call `/preview`, `/generate` or other routes with curl to stand in for a click, and do not patch app state.
- Capture the action and what it changed: the page before and after, plus the side effect, such as the `.docx`/`.pdf` written, the account in the list, the 常用报告 card that stays after a reload.
- Open produced reports and check their content (`python-docx`, `pypdfium2`; `tests/live_app.py` `report_text` shows how). A success line alone is not proof that the right report was made.
- What the verification app switches off, check by observing. On the Mac, `打印` and 常用报告 printing build the PDF but send nothing to a printer, and nothing opens Word. The printer itself is proven only by the Windows run (Printing above).

For a before/after pair of one screen on the base and on your branch, `bash scripts/evidence.sh STEPS.py NAME` already exists (see `CODING_STANDARDS.md`). This skill is for driving and checking. That script makes the two pictures for a PR.

## Cleanup

```bash
bash .agents/skills/verify-spm/scripts/cleanup.sh "$RUN"
```

It closes the browser session `verify-spm-$RUN`, stops the recorded pid with SIGTERM (only if it is still this run's `serve.py`, never by name), and checks that the app's temporary data folder is gone. It keeps `verify-evidence/$RUN/` and lists it. Run it after failed attempts too. Never stop an app you did not launch, and never drive the app installed on the user's own computer (its port is in `运行端口.txt`).

## Not covered here

Say so in a report. Do not imply these were verified:

- 方总's own Condmaster database. The local SQL Server has the same tables and the recorded export, not his live data or his Condmaster version.
- `/db` 保存 (never pressed: it writes the repo's `settings.ini`).
- The real vendor key. Certificates here are signed by the run's test key.
- A paper printer. The Windows run proves everything up to the printer driver.
- The licence screens (machine code, activation, clock checks). The licence check is opened for verification. Licence behavior is covered by the tests.
- Windows-only steps other than printing: the folder picker (`选择…` says to type the path on other systems), opening Word, the desktop launcher (`python -m spm_report`), the installer.
- The command line `python -m spm_report.cli`, a separate surface not mapped yet.
- First-run setup (`/setup`, no accounts yet). The harness always creates `admin` and `op`.
