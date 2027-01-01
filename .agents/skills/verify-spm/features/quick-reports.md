# 常用报告 cards

A person saves the current choice (machines, measurements, period) as a card at the top of the main page. A single click on a card prints a report for those machines with the latest data. Cards can be renamed (double click), dragged to reorder, and deleted (✕, no confirm, with 撤销). Cards are saved in one server file shared by every account, at most 30.

## Sub-features

- `quick-new`: 新建 (`#qadd`) adds a `.q.new` card with a name box and `N 台`. With no card yet, `#qs` reads `选择设备后点击「新建」保存为常用报告，之后可一键打印`.
- `quick-save`: Enter or leaving the box saves the card (`/quick/save`), and Esc cancels. An empty name saves the default name. `#qn` shows the count (`1 个`).
- `quick-persist`: the card is still there after a reload.
- `quick-print`: a single click re-ticks the form to the card and prints. The answer is a toast: `.snack b` reads `已打印 P 页 · <name>` and `.snack a` reads `打开 PDF`. Here only the PDF is built.
- `quick-delete`: ✕ removes the card at once. The toast reads `已删除「<name>」` with the action `撤销`.
- `quick-guards`: 新建 with nothing ticked gives `请先选择设备`; with no measurement, `请先选择测量值`. The 31st card is refused.

## How to get to it (user POV)

- Main page, the `常用报告` section at the top, with `新建` on its right.

## Driving it with agent-browser

Preconditions: baseline from `README.md`. Signed in as `admin`, 3 machines ticked, no card yet in this RUN.

- **New card.** `agent-browser click '#qadd'`. `get count '#qs .q'` is `1`, `get count '#qs .q.new input'` is `1`, and `get text '#qs .q.new .n'` is `3 台`.
- **Name and save.** `agent-browser fill '#qs .q.new input' 每日三台`, `agent-browser press Enter`. `get text '#qs .q .nm'` is `每日三台` and `get text '#qn'` is `1 个`.
- **Persist.** Wait 1 s, then `agent-browser open "$URL/"`. `get text '#qs .q .nm'` is `每日三台`.
- **Print from the card.** `agent-browser click '#qs .q .nm'`, then poll `get text '.snack b'` until it matches `已打印 P 页 · 每日三台`. `get text '.snack a'` is `打开 PDF`.
- **Delete.** `agent-browser click '#qs .q .x'`. `.snack b` reads `已删除「每日三台」`, `.snack a` reads `撤销`, and `get count '#qs .q'` is `0`. Wait 1 s, reload, and it is still `0`.
- **Proof.** Screenshot `#qsec` after the reload, and save the toast texts.

## Gotchas

- Saving is a fetch the page does not wait for. Wait about 1 s after Enter or ✕ before reloading, or the reload can race the save.
- A single click prints after 250 ms, and a double click cancels that and renames. Two clicks more than 250 ms apart print twice.
- `.x` is invisible until hover, but it can be clicked. A screenshot will not show it.
- The toast hides after 8 s, but `.snack b` keeps its text, so read the text, not the visibility.
- Cards are shared by all accounts. An Operator's card prints from the Operator's database. With none chosen, the answer is `「<name>」未打印：管理员尚未选择数据库，请联系管理员。`
- A card whose machines left the database prints the rest and names the missing ones (`（X、Y 已从数据库中移除，未打印）`).
