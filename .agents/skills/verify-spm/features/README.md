# SPM report app verification map

This folder is the maintained source for verifying what a person does in the SPM report app. Read this index, then use the matching feature file as the recipe.

## Baseline preconditions

- `launch.sh RUN` printed `ready`, and `doctor.sh RUN` exits 0 (`../SKILL.md`).
- `AGENT_BROWSER_SESSION=verify-spm-$RUN` and `URL` are set as in `../SKILL.md` Launch.
- The data is the recorded Database export: database `BONM`, machines `YM-7001` 主齿轮箱, `YM-7001A` 分配箱, `PG-7006` 熔融泵齿轮箱 (with readings), and `D-00001` 测试 (no readings, so it cannot be ticked).
- Accounts `admin` (Admin) and `op` (Operator), password from `state.json`.
- Never drive an app this run did not launch.

## Driving conventions

- Start each recipe signed out (`agent-browser open "$URL/logout"`), then sign in as the recipe says.
- A run's data persists between recipes: accounts added, 常用报告 saved, reports written, failed sign-ins counted. For a clean start, clean up and launch a new RUN.
- Prefer `name=` and `id` handles from the recipes over refs from `snapshot -i`. Refs change on every page load.
- After a click that asks the server (preview, 常用报告, 打印), poll the element that changes. Do not sleep a fixed time.
- Radios need `agent-browser click`. `check` on a radio does not fire the page's change handler.
- `button:has-text(...)` is not an agent-browser selector: it matches nothing, and `is enabled` on it still answers `true`. Use `agent-browser find text <text> click`, ids and classes, or `eval`.
- The main page restores each account's last form. `已选 3 台` holds only on that account's first visit in a RUN.
- Every account change needs the 身份验证 dialog once per sign-in (`accounts.md`).
- Never press `/db` 保存. It writes the repo's real `settings.ini` (`admin-settings.md`).

## Proof and skip reporting

- Save screenshots and DOM answers under `verify-evidence/$RUN/` with the feature ID in the file name.
- Prove a change by its side effect too: the report file's content, the account list after a reload, the card after a reload.
- A path you could not drive is reported as not verified, with the command tried and what was missing. Never report it as verified through another path.

## Features

- [Sign in and roles](./sign-in.md): sign-in, wrong password and lockout, remember the account, sign out, what an Operator may not open.
- [Make a report](./report.md): tick machines, choose the period and the measurements, see the preview, generate Word or PDF, download, the error messages, 打印 (builds the PDF only here), 演示报告.
- [常用报告 cards](./quick-reports.md): save the current choice as a card, reload, print from a card (toast answer), delete with 撤销.
- [Accounts](./accounts.md): the Admin adds an Operator behind the 身份验证 dialog, the 5-rule password checklist, sign-in as the new account, delete with its confirm row.
- [Database and pictures](./admin-settings.md): `/db` connection form (refusal only here), the 数据库 section, measuring-point pictures, 高级选项 (title, alarm limits) carried into the Word file.

Last full pass (12-28, `/pstack:maintain-verification-skill`): every feature was read from source and driven live on commit ecbf039. The same day these became drivable:
- reset certificates, signed by the run's test key (`issue_cert.py`);
- a passing `/db` test and reports read from SQL Server (`sql_up.py`, `--sql`);
- real printing on Windows (`verify-print.yml`).

Still not verified: `/db` 保存 (writes the repo's `settings.ini`), opening files, and a paper printer.
