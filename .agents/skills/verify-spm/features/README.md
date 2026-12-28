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

## Proof and skip reporting

- Save screenshots and DOM answers under `verify-evidence/$RUN/` with the feature ID in the file name.
- Prove a change by its side effect too: the report file's content, the account list after a reload, the card after a reload.
- A path you could not drive is reported as not verified, with the command tried and what was missing. Never report it as verified through another path.

## Features

- [Sign in and roles](./sign-in.md): sign-in, wrong password and lockout, remember the account, sign out, what an Operator may not open.
- [Make a report](./report.md): tick machines, choose the period and the measurements, see the preview, generate Word or PDF, download, 打印 (builds the PDF only here).
- [常用报告 cards](./quick-reports.md): save the current choice as a card, rename, reload, print from a card.
- [Accounts](./accounts.md): the Admin adds an Operator, sets a password (the password rule), deletes an account.
- [Database and pictures](./admin-settings.md): `/db` connection form (refusal only here), `/pictures` measuring-point pictures, 高级选项 (title, decimals, alarm limits).

Live-proven when this map was made (12-28): `report` (generate Word, download, content check). The other recipes come from the source and a first look at each page. Prove each one the first time you rely on it, and fix this map where it is wrong.
