# Sign in and roles

The login page asks for 账号 and 密码. An Admin sees the whole app. An Operator makes reports but cannot open the account, database or picture pages. Five wrong passwords for one name lock it for 5 minutes (`spm_report/login_guard.py`). The count is per name, unknown names included, and a successful sign-in clears it.

## Sub-features

- `signin-ok`: right password → the main report page (`#s_m` present).
- `signin-wrong`: wrong password or unknown name → `账号或密码错误。如浏览器自动填入了旧密码，请清空后重新输入。`, the login form stays.
- `signin-lockout`: tries 1–5 wrong all show `账号或密码错误`. The 6th try, even with the right password, shows `密码错误次数过多，请 5 分钟后再试。`.
- `signin-remember`: 记住账号 (`#keep`, checked by default) is browser-only. On submit it stores the name in `localStorage['spm_user']`, and the login form fills it next time.
- `signout`: 退出 (`/logout`) shows the login page at the `/logout` address. There is no redirect.
- `role-operator`: an Operator on `/admin`, `/db` or `/pictures` gets `仅管理员可管理账号。` / `仅管理员可修改数据库连接。` / `仅管理员可更换测点图。` with a 返回 link. The Operator's main page has no 账号管理 link, no 高级选项 (`#title` absent) and no 数据库 section.
- `forgot`: 忘记管理员密码 (`/forgot`) shows the machine code and resets the first Admin account with a vendor reset certificate (`cert`, `new`, `confirm`).

## How to get to it (user POV)

- Open the app's address. Signed out, every page shows the login form, except `/ping`, `/logout` and `/forgot`, which need no sign-in.
- 退出 in the top bar of any page.
- 忘记管理员密码 under the login form.

## Driving it with agent-browser

Preconditions: baseline from `README.md`. `$PW` is the password from `state.json`.

- **Sign in.** `agent-browser open "$URL/logout"`, `agent-browser fill 'input[name=user]' op`, `agent-browser fill 'input[name=password]' "$PW"`, `agent-browser press Enter`. `agent-browser get count '#s_m'` is `1`. `agent-browser eval "localStorage.getItem('spm_user')"` is `"op"`.
- **Operator refused.** For `admin`, `db` and `pictures`: `agent-browser open "$URL/<page>"`, and `agent-browser eval 'document.body.innerText'` starts with the matching `仅管理员可…。返回`. On `/`, `agent-browser get count '#title'` is `0`.
- **Sign out.** `agent-browser open "$URL/logout"`. `get url` ends in `/logout`, `get count 'input[name=password]'` is `1`, and `eval "document.querySelector('input[name=user]').value"` is `"op"` (remembered).
- **Forgot, no certificate.** `agent-browser open "$URL/forgot"`. The text has `重设管理员密码` and `机器码` (the same code as `machine` in `state.json`). Fill `input[name=new]` and `input[name=confirm]` with `Spm-Test1!`. The submit button enables only when all 5 checklist lines (`ul.pwr li`) have class `ok`. `agent-browser click 'form button'`. The text has `请先选择供应商提供的重设证书`.
- **Forgot, with certificates.** Make them with `issue_cert.py` (`../SKILL.md`, Reset certificates). For each one: open `/forgot`, `agent-browser upload 'input[name=cert]' <file>`, fill `new` and `confirm` with a password that passes the rule, and `click 'form button'`.
  - The valid one gives `密码已重设，请使用 admin 和新密码登录`. `admin` then signs in with the new password, and the old one gives `账号或密码错误`.
  - The same file again gives `该重设证书已使用，请联系供应商重新获取`.
  - `--expired` gives `该重设证书已过期，请联系供应商重新签发`.
  - `--other-pc` gives `该证书与本机不匹配，请将机器码发送给供应商重新签发`.
  - `--not-reset` gives `该文件不是重设证书，请联系供应商重新签发`.
  - Every refusal keeps the machine code and a `返回登录` link.
- **Lockout, run last.** Five times: sign in as `op` with `wrong-pass`. Each shows `账号或密码错误`. Then sign in as `op` with `$PW`. The text has `密码错误次数过多，请 5 分钟后再试。`, and `get count '#s_m'` is `0`.
- **Proof.** Screenshot each refusal, the login form after sign-out, and the locked page.

## Gotchas

- The lock message appears on the 6th try, not the 5th. The 5th try sets the lock but still shows the wrong-password text.
- Lockout counts persist for the run (`login_guard.json` in the data folder). Lock an account you will not need again in this RUN.
- A run trusts only its own test key, so a certificate from the real vendor tool is refused here (`证书无效…`). Use `issue_cert.py`. The reset changes `admin`'s password for the rest of the RUN.
- Fill both fields every time. The browser may refill an old password, and the app's wrong-password message says so.
- A wrong password is HTTP 401, a lock is 429, and a trial or clock refusal is 403. Read the text either way.
