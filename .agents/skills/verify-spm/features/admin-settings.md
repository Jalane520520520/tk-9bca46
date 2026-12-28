# Database and pictures

These are Admin-only settings:
- the SQL Server connection (`/db`);
- the database in use (the main page's 数据库 section);
- one measuring-point picture per machine (`/pictures`, or ＋ on a machine row);
- the main page's 高级选项: report title, decimals and alarm limits. 高级选项 saves with every preview and has no save button.

## Sub-features

- `db-form`: `/db` (`form#dbf`) has 连接方式 本机 / 远端主机, 服务器 *, 身份验证 (SQL 身份验证 / Windows 身份验证), 账号 and 密码. 端口 appears only for 远端主机. 保存 (`form#dbf button.go`) stays disabled until 测试数据库连接 succeeds, and its title reads `请先测试连接，连接成功后方可保存`.
- `db-test-refused`: 测试数据库连接 shows the reason in `p.note.err`, and 保存 stays disabled. It always goes through the SQL code, whatever the run's data source.
- `db-choose`: the main page's `› 数据库 <name>` section has `#dbsel`, 选定 (`#dbgo`, which also makes it the Operators' database) and the link 连接设置… to `/db`.
- `pictures-upload`: `/pictures` (URL only; no page links to it) has one form per machine of the first database. A saved picture gives `<no> 的测点图已保存`, and the row shows `已有图片 ✓`. The preview shows it in place of `［测点图位置］`, and the machine's thumb gets class `thumb has`. ＋ on a machine row uploads the same way, inline.
- `pictures-refused`: a non-picture gives `请选择图片文件（PNG、JPG、BMP、GIF、TIF）`. A fake picture gives `该文件不是有效的图片` or `该图片已损坏，请重新选择`. Over 15 MB gives `图片超过 15 MB，请压缩后重试`.
- `advanced-title`: `#title` redraws `#preview .ttl` live. An empty title shows `#titlewarn` `表头为空`.
- `advanced-limits`: `th|<item>|预警/停机` add a limit line such as `HDm（HDn）：预警 1.00` in the picture box. Values at or above the limit get `⚠`, and a 报警统计 block is added. A non-number shows `<item> 预警：请输入数字，报告仍使用上次的值 <old>`. `th_for` sets limits for one machine only.

## How to get to it (user POV)

- Main page, expand `› 数据库`, and either use 选定 or follow 连接设置… to `/db`.
- Main page, ＋ next to a machine (inline picture), or open `/pictures`.
- Main page, expand `› 高级选项 表头、位数、限值`.

## Driving it with agent-browser

Preconditions: baseline from `README.md`. Signed in as `admin`. A small real PNG: `"$PYTHON" -c "from PIL import Image; Image.new('RGB',(40,30),(200,30,30)).save('verify-evidence/$RUN/pic.png')"`.

- **DB form.** `agent-browser open "$URL/db"`. `get text 'form#dbf'` has `连接方式`, `服务器 *` and `身份验证`. `eval 'document.querySelector("form#dbf button.go").disabled'` is `true`.
- **DB test passes (run launched with `--sql`, `sql_up.py` running).** `fill 'input[name=host]' 127.0.0.1`, `select 'select[name=auth]' sql`, `fill 'input[name=user]' spm_reader`, `fill 'input[name=password]' <reader_password from verify-evidence/sqlserver.env>`, `find text 测试数据库连接 click`. `p.note.ok` reads `连接成功，1 个库`, the chip shows `BONM`, and 保存 becomes enabled (do not press it). A wrong password gives `登录失败：账号或密码错误`.
- **DB refusal.** `fill 'input[name=host]' '127.0.0.1,1'` and `agent-browser find text 测试数据库连接 click`. Poll `get text 'p.note.err'`: expect one of `本机缺少数据库组件（pyodbc），请重新安装软件` (no network attempt), `未安装数据库驱动（ODBC Driver 18 for SQL Server），请联系供应商`, or `无法连接到主机 127.0.0.1,1：…` (a real attempt, up to 10 s). Record which. 保存 is still disabled.
- **Picture refused.** `agent-browser open "$URL/pictures"`, `agent-browser upload 'input[name=picture]' <a .txt file>`, then `eval 'document.querySelector("form[action=\"/pictures/upload\"] button").click()'`. `get text 'p.note.err'` is `请选择图片文件（PNG、JPG、BMP、GIF、TIF）`.
- **Picture upload.** The same with `pic.png`. `get text 'p.note.ok'` is `YM-7001 的测点图已保存` (the first form is `YM-7001`). On `/`, poll `get count "#preview img[src*='/picture?m=']"` until it is `1`. `eval "document.querySelector('[data-no=\"YM-7001\"]').className"` is `thumb has`.
- **Title.** `eval 'document.querySelectorAll("details").forEach(d=>d.open=true)'`, then `fill '#title' 测试标题`, and poll `get text '#preview .ttl'` until it reads `测试标题`. `fill '#title' ''`: `get text '#titlewarn'` is `表头为空`.
- **Limits.** `fill 'input[name="th|HDm|预警"]' 1`, `click '#s_m'`, and poll `get text '#preview'` until it has `HDm（HDn）：预警 1.00` and `报警统计`. `fill … abc` gives the `.fieldmsg` `HDm 预警：请输入数字，报告仍使用上次的值 1`.
- **Into the file.** Set the limit back to `1`, then generate Word (see `report.md`) and download `#done a[download]`. The .docx has `测试标题`, `HDm（HDn）：预警 1.00`, `⚠`, and the uploaded picture (`len(doc.inline_shapes)` ≥ 1).
- **Proof.** Screenshot each page and the preview before cleanup.

## Gotchas

- Never press `/db` 保存 in a verification run, even when the test passes and enables it. It writes the repo's real `settings.ini`, not the run's data folder.
- `p.note` alone also matches the grey hint `远端主机：…`. Read `p.note.ok` or `p.note.err`.
- `button:has-text(...)` is not an agent-browser selector. It matches nothing, and `is enabled` on it still answers `true`. Use `find text … click`, or ids and classes.
- Pictures are written into the run's data folder (`pics`), which cleanup deletes. Screenshot and download before cleanup.
- `/pictures` lists only the first database's machines.
- An Operator gets `仅管理员可…` on `/db` and `/pictures`. 高级选项 and 数据库 are simply absent for them, and the server drops those fields.
