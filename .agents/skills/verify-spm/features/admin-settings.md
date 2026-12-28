# Database and pictures

Admin-only settings: the SQL Server connection (`/db`), one measuring-point picture per machine (`/pictures`), and the main page's 高级选项 (report title, decimals, alarm limits per measurement).

## Sub-features

- `db-form`: `/db` shows 本机 / 远端主机, the server name, 登录方式 (SQL 身份验证 / Windows 身份验证), user and password. 保存 stays disabled until a test passes.
- `db-test-refused`: 测试数据库连接 against a server that does not answer gives a refusal with the reason. This is the only `/db` path a verification run can drive.
- `pictures-upload`: `/pictures` has one file input (`name=picture`) and 上传 per machine. The uploaded picture appears in the report preview at `［测点图位置］`.
- `pictures-refused`: a non-picture or a picture over 15 MB is refused (`图片超过 15 MB，请压缩后重试`).
- `advanced-title`: 高级选项 `#title` changes the report title in the preview and the file.
- `advanced-limits`: the alarm-limit fields `th|<measurement>|正常/预警/停机` set the limits shown in the report.

## How to get to it (user POV)

- Main page, `› 数据库 BONM` (expand) and its button, or open `/db`.
- Main page, `＋` next to a machine, or open `/pictures`.
- Main page, `› 高级选项 表头、位数、限值` (expand). Admin only.

## Driving it with agent-browser

Preconditions: baseline from `README.md`. Signed in as `admin`.

- **DB form.** `agent-browser open "$URL/db"`. `agent-browser is enabled 'button:has-text("保存")'` is false.
- **DB refusal.** Fill the server box with `127.0.0.1,1` and click `测试数据库连接`. The page shows a refusal reason and 保存 stays disabled.
- **Picture upload.** `agent-browser open "$URL/pictures"`, then `agent-browser upload 'input[name=picture] >> nth=0' <a small png>` and click the 上传 next to it. Back on `/`, the preview for that machine shows the picture instead of `［测点图位置］`.
- **Title.** Expand 高级选项, `agent-browser fill '#title' 测试标题`, poll `get text '#preview'` until it shows `测试标题`. Generate a Word report (see `report.md`) and check the title in the file.
- **Proof.** Screenshot each page after the change and the preview that shows it.

## Gotchas

- No SQL Server is reachable from a verification run, so `db-test-refused` proves only the refusal path. A passing connection test and 保存 are not verified. Say so.
- The DB test makes a real network attempt to the server you type. Use `127.0.0.1` with a closed port, never a real customer address.
- Pictures are written into the run's data folder (`pics`), which cleanup deletes. Screenshot the preview before cleanup.
- An Operator gets `仅管理员可…` on all of these (see `sign-in.md`).
