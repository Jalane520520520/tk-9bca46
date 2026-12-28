# Accounts

At `账号管理` (`/admin`), the Admin manages who may sign in. The Admin can add an Operator (正式, 试用 3 天 or 试用 7 天), change an account's password or name, and delete an account. Every change first asks for the Admin's own password in a 身份验证 dialog, once per sign-in, for up to 2 hours. A new password must meet 5 rules: at least 8 characters, an uppercase letter, a lowercase letter, a number and a symbol (`spm_report/password_rule.py`). A checklist under the box turns each rule green, and the button works only when all 5 are met.

## Sub-features

- `accounts-list`: `/admin` lists each account with its role (and trial state) and a `管理` link (`/admin?edit=<name>`), plus `添加操作员…` (`/admin?edit=%2B`).
- `accounts-weak`: on the add form, a weak password leaves `添加` (`button.go`) disabled. The server refusal `密码不符合要求：…` shows only if the button is forced.
- `accounts-confirm`: the first change in a sign-in shows `form.dlg`: `身份验证` / `要添加操作员“op2”，请输入您的密码。` (or `要删除…`, `要改…`) with `input[name=confirm_pw]` and 确认 (`form.dlg button.go`). A wrong password gives `密码不对`.
- `accounts-add`: `已添加操作员 op2`. Trial: `已添加试用账号 op2（有效期 3 天，自首次登录起计算）`. Duplicate: `该账号已存在`.
- `accounts-edit`: `管理` opens a row with a new password and a new name (`newname`, not shown for yourself) and saves with `/admin/save`.
- `accounts-delete`: `管理` → `删除` (`a.del`) → `确定删除“op2”？删除后该账号将无法登录。` → `form[action="/admin/delete"] button.del` → `已删除 op2`. Your own row has no 删除.
- `accounts-signin`: the new account signs in as an Operator. It has no 账号管理 link, and `/admin` answers `仅管理员可管理账号。`

## How to get to it (user POV)

- Signed in as Admin, `账号管理` in the top bar of the main page.

## Driving it with agent-browser

Preconditions: baseline from `README.md`. Signed in as `admin`. No account named `op2` yet. `$PW` from `state.json`.

- **Open.** `agent-browser open "$URL/admin"`. `get count 'a[href^="/admin?edit="]'` is the number of accounts plus 1.
- **Weak password.** `agent-browser open "$URL/admin?edit=%2B"`, `fill 'input[name=name]' op2`, `fill 'input[name=password]' 123`. `is enabled 'form[action="/admin/adduser"] button.go'` is `false`. Screenshot the checklist.
- **Add.** `fill 'input[name=password]' 'Spm-Test1!'`. The button is enabled. `click 'form[action="/admin/adduser"] button.go'`. In the 身份验证 dialog, `fill 'input[name=confirm_pw]' "$PW"` and `click 'form.dlg button.go'`. `get text 'p.note'` is `已添加操作员 op2`, and `/admin` lists `op2` as 操作员.
- **New account signs in.** Sign out, then sign in as `op2` / `Spm-Test1!`. `get count '#s_m'` is `1` and `get count 'a[href="/admin"]'` is `0`. `open "$URL/admin"` reads `仅管理员可管理账号。返回`.
- **Delete.** Sign in as `admin` again. `open "$URL/admin?edit=op2"`, `click 'a.del'`. The confirm row reads `确定删除“op2”？…`. `click 'form[action="/admin/delete"] button.del'`. The 身份验证 dialog comes back after a new sign-in: confirm it as above. `get text 'p.note.ok'` is `已删除 op2`, `/admin` has no `op2`, and signing in as `op2` gives `账号或密码错误`.
- **Self.** `open "$URL/admin?edit=admin"`. `get count 'a.del'` is `0`.
- **Proof.** Screenshot `/admin` after each change, the disabled add button, and the confirm row.

## Gotchas

- The add button is `button.go` with no `type` attribute. `[type=submit]` matches nothing.
- The 身份验证 dialog appears again after every new sign-in. A recipe that signs out and back in must answer it again. If it skips the dialog, the change is silently not made.
- There is no role change and no "last Admin" guard in the UI. The only guard is that you cannot delete yourself.
- On a refusal, the form keeps name, new name and trial, but the password box comes back empty.
- Accounts persist for the RUN. Use a new name per recipe run, or launch a new RUN.
