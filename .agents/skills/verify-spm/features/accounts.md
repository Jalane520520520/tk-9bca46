# Accounts

The Admin manages who may sign in, at `账号管理` (`/admin`): add an Operator (正式, or 试用 3 天), change an account's password, and delete an account. New passwords must pass the password rule (`spm_report/password_rule.py`). A weak one is refused with the reason, and the form keeps what was typed.

## Sub-features

- `accounts-list`: `/admin` lists each account with a `管理` link (`/admin?edit=<name>`).
- `accounts-add`: `添加操作员…` (`/admin?edit=%2B`) → form `/admin/adduser` with `name`, `password`, `trial` (正式 / 试用 3 天).
- `accounts-weak`: a weak password is refused with the rule's reason.
- `accounts-edit`: `管理` → change the password (`/admin/save`).
- `accounts-delete`: delete an account (`/admin/delete`).
- `accounts-signin`: the new account can sign in, and has the Operator's limits.

## How to get to it (user POV)

- Signed in as Admin, `账号管理` in the top bar of the main page.

## Driving it with agent-browser

Preconditions: baseline from `README.md`. Signed in as `admin`. No account named `op2` yet.

- **Open.** `agent-browser open "$URL/admin"`. `agent-browser get count 'a[href^="/admin?edit="]'` counts the 管理 links plus 添加操作员….
- **Weak password.** `agent-browser open "$URL/admin?edit=%2B"`, fill `input[name=name]` with `op2` and `input[name=password]` with `123`, then `agent-browser click 'form[action="/admin/adduser"] [type=submit]'`. The page states why the password is refused, and `/admin` has no `op2`.
- **Add.** Same with a password that passes the rule. Then `/admin` lists `op2`.
- **New account signs in.** Sign out and sign in as `op2`. The main page loads, and `/admin` answers `仅管理员可管理账号`.
- **Delete.** As `admin`, `管理` on `op2`, delete. `/admin` no longer lists it, and signing in as `op2` fails.
- **Proof.** Screenshot `/admin` before and after each change, and the weak-password refusal.

## Gotchas

- The rule's exact wording and its symbol set are in `spm_report/password_rule.py`. Read it before choosing a "strong" test password.
- Deleting or demoting the last Admin should be refused. Check that refusal rather than assume it.
- Accounts persist for the RUN. Add with a new name per recipe run, or launch a new RUN.
