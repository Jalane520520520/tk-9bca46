
# SPM Report (振动测量报告) — Security Architecture

## Overview
`spm_report` is a Windows-first desktop application that generates vibration-measurement
Word/PDF reports from a Condmaster SQL Server database. It runs a **local HTTP server**
(`spm_report/web.py`, `http.server.ThreadingHTTPServer`) that serves an HTML UI to a
browser on the same machine, behind a built-in username/password login. The product is
license-gated (Ed25519-signed install certificate) and supports time-limited trial accounts.

There is **no reverse proxy, WAF, or gateway in the repository**. All checks described
below are the only ones present; nothing upstream sanitises input.

## Trust zones
1. **Browser / loopback client** — the HTML UI. Requests arrive at the `Handler`
   (`web.py`). Although intended for localhost, the handler itself does not restrict the
   client's address; trust in "localhost only" depends on the bind address chosen by the
   launcher (not confirmed in the audited scope). Treat all request bodies, cookies,
   multipart uploads, and query strings as attacker-controlled.
2. **Authenticated application zone** — after `/login`, a session token
   (`secrets.token_urlsafe(16)`) maps to `(name, role)` in the in-memory
   `web_state.SESSIONS`. Roles: `admin` and `operator` (`spm_report/roles.py`).
   Admin-only routes additionally require a "sudo" password re-entry
   (`web_state.SUDO`, 2 h) before account mutations.
3. **On-disk state (same trust as the OS user)** — `users.json` (account store),
   `settings.ini` (DB connection incl. DB password), `license.lic`,
   `license_state.json`, `machine_id.json`, `.dev_key`. Protected by Windows DPAPI
   on Windows, or by a **repeating-key XOR with an adjacent key file on non-Windows**
   (`spm_report/secret.py`).
4. **External SQL Server (Condmaster)** — read-only data source
   (`spm_report/sources/sql.py`). Connections use `ApplicationIntent=ReadOnly` and a
   query allow-list guard (`check_read_only`). Credentials come from `settings.ini`.
5. **Vendor (offline signer)** — issues Ed25519-signed install/reset certificates bound
   to a machine code. The embedded public key verifies them (`spm_report/license.py`).

## Primary data flows
- **Login**: browser → `POST /login` → `web_post_login._post_login` → `auth.verify`
  (PBKDF2-HMAC-SHA256, 200k iters, `hmac.compare_digest`) → `auth.check_access`
  (trial/expiry/clock check) → session cookie `s=` (`HttpOnly; SameSite=Strict`).
- **Report generation**: browser form → `web_post_report` → `make_report` →
  `SqlSource` → parameterised ODBC queries (`cur.execute(sql, params)`) against the
  Condmaster DB. Query *templates* come from the shipped `queries.sql`, filtered by
  `check_read_only`; request-derived values (machine numbers, date ranges) are passed
  only as bound parameters.
- **Licensing**: `license.check` reads `license.lic`, verifies the Ed25519 signature
  over a canonical JSON payload, checks the machine binding and expiry, and persists an
  anti-rollback "last seen date" in `license_state.json` / registry, authenticated by an
  HMAC keyed on the machine code.
- **Forgot-password**: `POST /forgot` (Access.ALWAYS, no login) → `auth.reset_with_certificate`
  → `license.check_reset` verifies a vendor-signed `reset_admin` certificate bound to the
  machine, then resets the admin password; replay blocked by a `reset_used` serial list.

## Availability / criticality
- The app is a single-user desktop tool; there is no documented HA/uptime SLA, systemd,
  or kubernetes config in the audited scope. Availability is **STANDARD / LOW**.
- Robustness features exist: atomic state writes (`atomic.write_atomic`), damaged-file
  quarantine (`state_files.set_aside` → `<name>.bad`), connection retry, and a graceful
  "closing" 503. These prioritise never-crash behaviour over strictness, which has
  security trade-offs (see vulnerability notes).

## Entity map
See `entities/` for: auth_module, license_module, secret_module, sql_source, config_module,
web_request_handler, state_persistence.
See `vulnerabilities/` for the bug classes relevant to this codebase.
