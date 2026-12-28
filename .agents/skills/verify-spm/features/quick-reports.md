# 常用报告 cards

A person saves the current choice of machines as a card at the top of the main page. A single click on a card prints a report with the latest data for those machines. Cards can be renamed (double click), dragged to reorder, and deleted (✕). They are saved on the server and stay after a reload.

## Sub-features

- `quick-new`: 新建 (`#qadd`) adds a card for the ticked machines, with a name box.
- `quick-save`: typing a name and pressing Enter saves the card (`/quick/save`).
- `quick-persist`: the card is still there after a reload.
- `quick-print`: clicking a card prints its machines with the latest data (`/quick/print`). Here it builds the PDF only.
- `quick-delete`: ✕ on a card removes it.

## How to get to it (user POV)

- Main page, the `常用报告` section at the top, `新建` on its right.

## Driving it with agent-browser

Preconditions: baseline from `README.md`. Signed in as `admin`. No card yet in this RUN.

- **New card.** Run `agent-browser click '#qadd'`. `agent-browser get count '#qs .q'` is `1`, and the card shows `3 台`.
- **Name and save.** Run `agent-browser fill '#qs .q.new input' 每日三台` and `agent-browser press Enter`.
- **Persist.** `agent-browser open "$URL/"`. Then `agent-browser get text '#qs'` has `每日三台`.
- **Print from the card.** Click the card (`agent-browser click '#qs .q'`), then poll the page text for the print answer. The answer must not say `未打印`.
- **Delete.** Click `#qs .q .x`, reload, and `get count '#qs .q'` is `0`.
- **Proof.** Screenshot the card row after the reload, and save the print answer text.

## Gotchas

- A single click prints, a double click renames, and a drag reorders. A click meant to focus the name box can start a print.
- An Operator's card prints from the Operator's chosen database. With no database chosen it answers `「name」未打印：…`. Read the reason.
- A card whose machines are gone from the database prints the rest and names the missing ones.
