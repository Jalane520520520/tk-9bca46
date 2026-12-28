# Make a report

A signed-in person ticks machines, chooses a period and which measurements to show, watches the preview update, and clicks 生成报告. The app writes a Word or PDF report into the output folder and shows a result line with a download link. 打印 builds the same report as a PDF and sends it to a printer. The verification app sends nothing to a printer.

## Sub-features

- `report-preview`: ticking a machine or changing the period or measurements redraws `#preview`.
- `report-word`: 生成报告 with Word writes a `.docx` and shows `已生成 N 台设备的报告：<file>（预计 P 页）`.
- `report-pdf`: the same with PDF writes a `.pdf`.
- `report-download`: the `下载报告` link (`a[download]`) returns the file just made.
- `report-print`: 打印 (`#prbtn`) builds the PDF and reports `已打印 P 页（N 台设备）`. No printer is used here.
- `report-period`: 只一条最新值 versus 时间段 with `date_from`/`date_to`.
- `report-empty`: a machine with no readings (`D-00001`) is shown but cannot be ticked.

## How to get to it (user POV)

- Sign in. The main page (`/`) is the report form.
- `演示报告` in the top bar (`/demo`) downloads a demo report made from demo data.

## Driving it with agent-browser

Preconditions: baseline from `README.md`. Signed in as `admin` (or `op`: same form, without 高级选项 and 数据库).

- **Main page loaded.** Run `agent-browser get text '#s_m'`. It reads `已选 3 台`. `agent-browser get count 'input[name=machine]:checked'` is `3`.
- **Preview.** Run `agent-browser get text '#preview'`. It starts with `第 1 页` and shows `设备编号：YM-7001`. Untick one machine with `agent-browser uncheck 'input[name=machine][value=PG-7006]'`, then poll `get text '#s_m'` until it reads `已选 2 台`.
- **Word.** Run `agent-browser check 'input[name=fmt][value=docx]'` and `agent-browser click '#gobtn'`, then poll `agent-browser get text '.done'` until it starts with `已生成`. Read the file name from that line.
- **Download and content.** Run `href=$(agent-browser get attr '.done a[download]' href)`, then `curl -s --noproxy '*' -b "$(agent-browser cookies | paste -sd';' -)" "$URL$href" -o "verify-evidence/$RUN/report-word.docx"`. Open it with `python-docx` (paragraphs and table cells) and check that the machines you ticked are in it (their measuring points, such as `YM-7001-01`) and the ones you unticked are not.
- **PDF.** Same with `input[name=fmt][value=pdf]`. Check the file starts with `%PDF` and its text (with `pypdfium2`) has the ticked machine numbers.
- **Print.** Click `#prbtn`, then poll `agent-browser get text '#printstatus'` while it reads `正在生成并打印…`. It ends as `已打印 P 页（N 台设备）`, or `没打印：<reason>`.
- **Proof.** Screenshot the page with the result line (`agent-browser screenshot verify-evidence/$RUN/report-word.png`) and keep the downloaded file.

## Gotchas

- The result line is rendered by the server after the form posts (`.done.ok`), or by script for 打印 (`#printstatus`). An error comes as `.done.err` with the reason. Read its text and do not treat it as a pass.
- `a[download]` alone first matches the top bar's `演示报告` link (`/demo`). Use `.done a[download]` for the report just made.
- The output folder (`#outdir`) is inside the app's temporary data folder. Download or copy the report before cleanup.
- 选择… (`#pickdir`) opens a folder picker only on Windows. Elsewhere it answers that you should type the path.
- On Linux without a Chinese font, PDF generation fails with `找不到可用的中文字体`. That is the machine, not your change (see `CLAUDE.md`).
- The page estimate (`预计 P 页`) is an estimate. Count the pages in the file if pages matter.
