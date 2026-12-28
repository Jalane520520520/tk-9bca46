# Sign in and roles

The login page (`/`, signed out) asks for 账号 and 密码. An Admin sees the whole app. An Operator makes reports but cannot open the account, database or picture pages. Five wrong passwords for one account lock it for 5 minutes (`spm_report/login_guard.py`).

## Sub-features

- `signin-ok`: right password → the main report page.
- `signin-wrong`: wrong password → the page says `账号或密码错误。…` and stays on the login form.
- `signin-lockout`: the 5th wrong try → `密码错误次数过多，请 5 分钟后再试。`
- `signin-remember`: 记住账号 (checked by default) fills the name next time.
- `signout`: 退出 (`/logout`) → the login page.
- `role-operator`: an Operator opening `/admin`, `/db` or `/pictures` gets `仅管理员可…` with a 返回 link.
- `forgot`: 忘记管理员密码 (`/forgot`) resets the Admin password with a vendor reset certificate.

## How to get to it (user POV)

- Open the app's address in a browser. Signed out, every address shows the login form.
- 退出 in the top bar of any page.
- 忘记管理员密码 under the login form.

## Driving it with agent-browser

Preconditions: baseline from `README.md`, signed out.

- **Sign in.** Run `agent-browser fill 'input[name=user]' admin`, `agent-browser fill 'input[name=password]' "$PW"`, `agent-browser press Enter`. `agent-browser get text '#s_m'` answers (the main page loaded).
- **Wrong password.** Same with a wrong password. `agent-browser eval 'document.body.innerText'` contains `账号或密码错误`. `get count 'input[name=password]'` is `1`.
- **Lockout.** Repeat the wrong password until the text has `密码错误次数过多`. Then the right password is refused too, with the same message.
- **Operator refused.** Sign in as `op`, `agent-browser open "$URL/admin"`. The text has `仅管理员可管理账号`. Same for `/db` (`仅管理员可修改数据库连接`) and `/pictures` (`仅管理员可更换测点图`).
- **Sign out.** `agent-browser open "$URL/logout"`. The login form is back, and `open "$URL/"` shows it too.
- **Proof.** Screenshot each refusal page and the login form after sign-out.

## Gotchas

- Lockout counts persist for the run (`login_guard.json` in the data folder). Run it last, or on an account you will not need again in this RUN.
- `forgot` needs a reset certificate signed with the vendor key, which a verification run does not have. Drive it only to its refusal (`请先选择供应商提供的重设证书`) and report the success path as not verified.
- The browser may refill an old password. The app's wrong-password message says so. Fill both fields every time.
