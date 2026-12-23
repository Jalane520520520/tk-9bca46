# Red team report: SPM report app (run claude-50636669643)

How to run a proof: `PYTHONPATH=.:redteam-results/claude-50636669643/tests .venv-app/bin/python -m pytest -p no:cacheprovider -o addopts="" redteam-results/claude-50636669643/tests/<file>`
Every test below FAILS on today's code. The harness (`tests/rt_support.py`) starts the real `web.Handler` on 127.0.0.1 with all state files in a temp folder. Full failing output: `pytest-output.txt`.

## Findings

| Finding | Area | Severity | File:line | How an attacker does it | Proof |
|---|---|---|---|---|---|
| Accounts file can be forged: anyone who can run the app's own `secret.unprotect/protect` as the same user turns an Operator into Admin | 2, 6 | high (Windows path by code reading, see note) | `auth.py:52-58,92-100`, `secret.py:13-52,62-72` | Operator, signed in to Windows as the same user, decrypts `users.json` (or the ProgramData `accounts.dat` mirror), sets `"role":"admin"` for their account, seals it again. DPAPI is called user-scope with no entropy (`secret.py:37,42`), so no secret is needed. No MAC over the content. | `tests/test_accounts_file_forgeable.py`: `assert 'admin' != 'admin'` (`auth.verify("op", ...)` returns admin) |
| Saved SQL password recoverable with no key | 5, 6 | medium-high (same Windows note) | `config.py:129-133`, `secret.py:62-80` | Anyone reading `settings.ini` as the same Windows user calls `unprotect(密码密文)` and gets the plain SQL login. | `tests/test_db_password_recoverable.py`: `assert 'Hunter2-real' != 'Hunter2-real'` |
| No limit on login guesses | 2 | medium | `web_post_login.py:48-65` | Script 100s of `POST /login` for `admin`; PBKDF2 costs 0.06 s each, nothing locks or slows. The `/admin/*` password dialog (`web_post_admin.py:~158`) has the same gap. | `tests/test_no_login_lockout.py`: 30 wrong guesses then the right password gives 200 |
| Session cookie survives a password reset | 2 | medium | `web_post_admin.py:177-181` (only a rename clears sessions, `:184-188`), `web_handler.py:57-62`, `web_state.py:SESSIONS` (no expiry; cookie lives 30 days) | A person who has an Operator's cookie keeps access after the Admin resets that password. | `tests/test_session_survives_password_reset.py`: old cookie still opens `/` (200) |
| ODBC connection string injection | 5 | low-medium | `sources/sql.py:62-66` | `SERVER=` and `DATABASE=` are not braced (only UID/PWD are, `:55-58`). A database name containing `;` (anyone who can create a database on that SQL Server) or the Admin host field adds keys, e.g. a second `SERVER=`, before `UID/PWD`. | `tests/test_connection_string_injection.py`: string has `SERVER=srv;DATABASE=x;SERVER=evil.example;...;PWD=p` |
| Unlimited request body read before login | 4 | low (server is loopback only) | `web_handler.py:100-102` (`rfile.read(Content-Length)`), `web_dispatch.py:48-52` (runs before auth) | Any local process posts a huge body to `/login`/`/forgot`; it is read fully into memory. 80 MB body: answered 401 after 0.56 s, process RSS 519 MB. | `tests/test_unbounded_body_before_login.py`: 40 MB answered 401, not 413 |
| Login timing lists real account names | 2 | low | `auth.py:122-133` (`if not user: return None` before the 200,000-round hash) | Time `POST /login`: unknown name 1 ms, real name ~60 ms. | `tests/test_login_timing_reveals_accounts.py`: unknown 0.005 s vs real 0.238 s (4 tries each) |

Note on the Windows rows: the tests run on the non-Windows backend (`secret.py:62-72`, XOR with `.dev_key` beside the file) because the runner is Linux. The Windows backend (`CryptProtectData`, flag `0x01` only, no entropy) is by code reading and was not run: user-scope DPAPI opens for every process of the same Windows user. If the Operators sit at the Windows login that runs the app, the seal gives no protection against them; if they are different Windows users, it does.

## Unproven (code points only, not run)
- `license.py:_mac`/`_state_paths`: the date-seal key is `sha256("spmstate|" + machine code)` and the machine code is written in clear to `机器码.txt` (`license.py:_write_code_file`). The seal stops no one: deleting `license_state.json`, the ProgramData copy and `HKCU\Software\SPMReport\state` plus a clock set back re-opens an expired certificate. Not run (needs Windows registry).
- Reset certificate (`license.py:check_reset`) has no expiry check; its replay guard (`reset_used`) lives in the accounts file, so restoring an older copy of that file allows one more use. Needs a vendor-signed certificate, not run.

## Attacked and found safe
- Operator reaching `/admin`, `/db`, `/pictures`, `/db/test`, `/admin/*`: 403 (`web_routes.py`, `web_dispatch.py`). Run.
- Operator changing the title, limits or database through the report form: `operator_form` strips them, saves need `is_admin`. Read + route test.
- `/download?f=../../etc/passwd` and another account's link: 404; only files registered for that account in this run (`web_report.made_file`). Run.
- Server reachable from other PCs: bound to `127.0.0.1` only (`web.py:84-86`, `desktop.py:226`).
- Certificate edit / move to another machine: Ed25519 signature over all fields, machine must match, `reset_admin` must be signed (`license.py:_verify,_judge,check_reset`). Code read.
- Forgot-password page without a certificate: needs a signed `reset_admin` certificate for this machine (`web_post_login.py:_post_forgot`). Code read.
- Picture upload / serve path escape: machine must exist in a database, names go through `render_word._safe`, extension whitelist, image header check, Admin only. Code read.
- Cross-site request forgery: cookie is `HttpOnly; SameSite=Strict`, host-bound to 127.0.0.1. Code read.
- HTML injection in account, database and device names: all `html.escape`d in `web_admin.py`, `web_login.py`. Code read.
- Password storage: PBKDF2-SHA256, 200,000 rounds, 16-byte salt, constant-time compare (`auth.py`). Not a finding.
