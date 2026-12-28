# Make a report

A signed-in person ticks machines, chooses a period and which measurements to show, and watches the preview update. Clicking 生成报告 makes the app write a Word or PDF report into the output folder and show a result line with a download link. 打印 always builds a PDF with the default name in the default folder, then sends it to a printer. The verification app sends nothing to a printer.

## Sub-features

- `report-preview`: any change to the form redraws `#preview` about 250 ms later. `#s_m`, `#s_i`, `#s_t`, `#pages` and `#warn` update with it. Each preview also saves the form as the user's last form, which the page restores next visit.
- `report-word`: 生成报告 with Word reloads the page with `#done` (class `done ok`) reading `已生成 N 台设备的报告：<file>（预计 P 页）　下载报告`.
- `report-pdf`: the same with PDF writes a `.pdf`.
- `report-download`: `#done a[download]` returns the file just made. `/download` serves only reports this account made.
- `report-print`: 打印 (`#prbtn`) puts `正在生成并打印…`, then `已打印 P 页（N 台设备）` in `#printstatus`. It ignores 文件名 and 保存到.
- `report-errors`: a bad period or empty choice shows the reason in `#pages` (class `err`) and, after 生成报告, in `#done` (class `done err`). Examples: `开始日期不能晚于结束日期`, `日期 <x> 格式无效，请按 yyyy/mm/dd 输入`, `请至少选择一台设备和一个测量值`.
- `report-empty`: a machine with no readings (`D-00001`, 无数据) is shown disabled.
- `report-demo`: 演示报告 (`/demo`) answers 302 to `/download?f=演示报告_…docx`.

## How to get to it (user POV)

- Sign in. The main page (`/`) is the report form.
- `演示报告` in the top bar.

## Driving it with agent-browser

Preconditions: baseline from `README.md`, signed in as `admin`, and this account's first visit in the RUN (otherwise the page restores its last form).

- **Main page.** `agent-browser get text '#s_m'` reads `已选 3 台`. `agent-browser is enabled 'input[name=machine][value=D-00001]'` is `false`. `get text '#preview'` starts with `第 1 页` and shows `设备编号：YM-7001`.
- **Untick.** `agent-browser uncheck 'input[name=machine][value=PG-7006]'`, then poll `get text '#s_m'` until `已选 2 台`.
- **Word.** `agent-browser check 'input[name=fmt][value=docx]'`, `agent-browser click '#gobtn'`, then poll `get text '#done'` until it starts with `已生成`. `get attr '#done' class` is `done ok`.
- **Download and content.** `href=$(agent-browser get attr '#done a[download]' href)`, then `curl -s --noproxy '*' -b "$(agent-browser cookies | paste -sd';' -)" "$URL$href" -o "verify-evidence/$RUN/report-word.docx"`. Read it with `python-docx` (paragraphs and table cells). The ticked machines' measuring points (such as `YM-7001-01`, `YM-7001A`) are in it, and `PG-7006` is not.
- **PDF.** The same with `input[name=fmt][value=pdf]`. The file starts with `%PDF`, and its text (via `pypdfium2`) has the ticked machines.
- **Bad period.** `agent-browser click 'input[name=period][value=range]'`, `fill 'input[name=date_from]' 2026/10/08`, `fill 'input[name=date_to]' 2026/01/01`, `click '#s_m'` (moves focus off the dates). Poll `get text '#pages'` until `开始日期不能晚于结束日期`. `get text '#dates + .fieldmsg'` is the same. `click '#gobtn'`, and `#done` reads the same with class `done err`.
- **Print.** `agent-browser click 'input[name=period][value=latest]'`, `click '#prbtn'`, then poll `get text '#printstatus'` while it reads `正在生成并打印…`. It ends as `已打印 P 页（N 台设备）`.
- **From SQL Server.** Launch with `--sql` (`../SKILL.md`, SQL Server) and do Word again. The page shows database `BONM`, the same 3 tickable machines, and the .docx has the same readings (for example HDm `-18.70` on `YM-7001-01`) without the `演示` mark.
- **Real printer.** Only on Windows: `.github/workflows/verify-print.yml` (`../SKILL.md`, Printing).
- **Demo.** `curl -s --noproxy '*' -b "<cookies>" -o /dev/null -w '%{http_code} %{redirect_url}' "$URL/demo"` gives `302 …/download?f=%E6%BC%94%E7%A4%BA…docx`.
- **Proof.** Screenshot the page with `#done`, and keep the downloaded files.

## Gotchas

- Radios need `click`, not `check`. `agent-browser check` on `input[name=period][value=range]` leaves the date boxes disabled.
- Read `#done` and `#printstatus` by id. Both have class `done`, `#printstatus` comes first in the page, and a bare `a[download]` first matches the top bar's 演示报告 link.
- The page remembers each account's last form. A later recipe may open with 2 machines ticked, so set what you need, and expect `#s_m` to show what the last drive left.
- The output folder (`#outdir`) is inside the app's temporary data folder. Download or copy reports before cleanup.
- 选择… (`#pickdir`) opens a folder picker only on Windows. Elsewhere it answers `无法打开文件夹选择窗口，请直接输入保存路径`.
- On Linux without a Chinese font, a PDF or 打印 gives the 程序错误 page or message with an error number, not `#done.err`. The font text `找不到可用的中文字体` is only in `server.log`. That is the machine, not your change (`CLAUDE.md`).
- `预计 P 页` is an estimate. Count the pages in the file if pages matter.
