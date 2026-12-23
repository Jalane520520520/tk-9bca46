# Attack log (run claude-50636669643)
All attacks ran against the real `web.Handler` on 127.0.0.1 with every state file in a temp folder (`tests/rt_support.py`); nothing outside `redteam-results/` was written.

## 1. Logins and roles - Operator opens Admin pages
- Target: web_routes.py:36-60, web_dispatch.py:_admits
- Command or input: logged in as `op`; GET /admin, /db, /pictures; POST /db/test
- Result: 403 on all four. Safe.

## 2. Logins and roles - Operator changes Admin-only settings through the report form
- Target: web_routes.py:operator_form, web_post_report._save_choices
- Command or input: reading code: `title`, `th_all`, `th_for`, `th|*` are dropped, `db` is fixed; saving needs is_admin
- Result: safe.

## 3. Report links - path escape on download
- Target: web_get.py:_get_download, web_report.made_file
- Command or input: `GET /download?f=../../etc/passwd` as op
- Result: 404. Links only exist for files this run registered for that account. Safe.

## 4. Logins - guess passwords with no limit
- Target: web_post_login.py:48-65
- Command or input: 30 x POST /login user=admin password=wrongN, then the right password
- Result: 30 x 401, then 200. No lockout, no delay. HOLE (tests/test_no_login_lockout.py)

## 5. Logins - old session after the Admin resets a password
- Target: web_post_admin.py:177, web_handler.py:57
- Command or input: op logs in; admin POST /admin/save name=op new=newpass123; op reuses the old cookie
- Result: GET / still 200 for op. HOLE (tests/test_session_survives_password_reset.py)

## 6. Logins - which names exist (timing)
- Target: auth.py:122 verify
- Command or input: 5 x POST /login for `nosuchuser` vs 5 x for `admin`, both wrong password
- Result: 0.006 s vs 0.30 s. HOLE, low (tests/test_login_timing_reveals_accounts.py)

## 7. Web server - huge body before login
- Target: web_handler.py:100-102
- Command or input: POST /login with an 80 MB body, no cookie
- Result: read completely, 401, process RSS 519 MB. HOLE, low (tests/test_unbounded_body_before_login.py)

## 8. Accounts file - forge a role
- Target: auth.py:save/_unseal, secret.py:55-80
- Command or input: unprotect users.json with `secret.unprotect`, set op role=admin, `secret.protect`, write back
- Result: `auth.verify("op", ...)` returns "admin". HOLE (tests/test_accounts_file_forgeable.py). Proven on the non-Windows backend; the Windows backend is DPAPI user scope with no entropy (secret.py:37,42), by reading the code, not run.

## 9. Database password at rest
- Target: config.py:129, secret.py
- Command or input: `save_db_settings` then `secret.unprotect(密码密文, folder)`
- Result: plain password returned with no extra key. HOLE (tests/test_db_password_recoverable.py), same Windows caveat as 8.

## 10. Database connection - ODBC string injection
- Target: sources/sql.py:60-70
- Command or input: `connection_string(settings, "x;SERVER=evil.example", driver)`
- Result: `...SERVER=srv;DATABASE=x;SERVER=evil.example;...UID=u;PWD=p`. HOLE (tests/test_connection_string_injection.py)

## 11. Network reach
- Target: web.py:84-86, desktop.py:226
- Command or input: grep for bind addresses
- Result: server binds 127.0.0.1 only; other PCs cannot connect. Safe.

## 12. Licence signature
- Target: license.py:_verify, _judge, check_reset
- Command or input: code reading: Ed25519 over customer/machine/issued/expires/serial/reset_admin; machine must equal; reset certificates need reset_admin
- Result: no way to edit a certificate or move it to another machine found. Safe.

## 13. Picture upload / serve
- Target: web_post_admin.py:_post_picture_upload, render_word.py:save_picture/find_picture, web_get.py:_get_picture
- Command or input: code reading: machine must exist in a database, file name goes through `_safe`, extension whitelist, image header check, Admin only
- Result: no path escape found. Safe.
