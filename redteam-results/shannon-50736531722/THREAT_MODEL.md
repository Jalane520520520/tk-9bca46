# THREAT_MODEL.md — SPM Report (振动测量报告)

## Deployment Intent

**Intent: PRODUCTION**

Rationale (PRODUCTION-SIGNAL CHECKLIST, run fresh against the current KB):
1. **FALSE** — Multiple entities are classified `CRITICAL` (auth_module,
   license_module, secret_module, web_request_handler) and `STANDARD`
   (config_module, sql_source, state_persistence). Either classification
   implies an operated/production component.
2. **FALSE** — `architecture.md` names an externally-reachable service: a
   **local HTTP server** (`spm_report/web.py`, `http.server.ThreadingHTTPServer`)
   bound to a browser client, with login, admin, and report endpoints.
3. **FALSE** — The KB describes a runtime entrypoint and a shippable, frozen
   (packaged) desktop application that is license-gated and installable
   (`.installed` marker, `ROOT` = executable dir when frozen).
4. **FALSE** — Components live under the production source root
   `spm_report/` (e.g. `spm_report/auth.py`, `spm_report/license.py`,
   `spm_report/web.py`, `spm_report/sources/sql.py`), not under
   test/sample/example directories.
5. **FALSE** — Entities document real untrusted external input crossing a trust
   boundary into privileged logic (unauthenticated HTTP POSTs to
   `/login`, `/setup`, `/forgot`; uploaded certificate and license bytes;
   multipart file uploads).

Because every one of the five checks is FALSE, the verdict is unambiguously
**PRODUCTION**.

## System Overview Summary

`spm_report` is a Windows-first desktop application that generates
vibration-measurement Word/PDF reports from a Condmaster SQL Server database.
It runs a **local HTTP server** (`http.server.ThreadingHTTPServer` in
`spm_report/web.py`) that serves an HTML UI to a browser on the same machine,
gated behind a username/password login. The product is license-gated via an
Ed25519-signed install certificate and supports time-limited trial accounts.

Key data flows:
- **Login:** browser → `POST /login` → `_post_login` → `auth.verify`
  (PBKDF2-HMAC-SHA256, 200k iters, constant-time compare) → `auth.check_access`
  (trial/expiry/clock check) → session cookie `s=` (`HttpOnly; SameSite=Strict`).
- **Report generation:** form → `web_post_report` → `make_report` → `SqlSource`
  → parameterised ODBC queries against the read-only Condmaster DB.
- **Licensing:** `license.check` reads `license.lic`, verifies an Ed25519
  signature over canonical JSON, checks machine binding and expiry, and persists
  an anti-rollback "last seen" watermark authenticated by a machine-code-keyed
  HMAC.
- **Forgot-password:** `POST /forgot` (unauthenticated) →
  `auth.reset_with_certificate` → `license.check_reset` verifies a vendor-signed,
  machine-bound `reset_admin` certificate, then resets the admin password
  (serial-replay blocked).

There is **no reverse proxy, WAF, or gateway in the repository** — every control
documented here is the only one present. Nothing upstream sanitises input.

## Trust Boundaries

The system's trust zones (per `architecture.md`) and the boundaries between them:

1. **Browser / loopback client → HTTP handler** — the primary external attack
   surface. All request paths, query strings, cookies, form fields, and
   multipart file uploads arriving at the `Handler`
   ([web_request_handler](entities/web_request_handler.md)) are
   attacker-controlled. **Critically, the handler does not itself restrict the
   client's source address** — "localhost only" is an *unenforced deployment
   assumption*. If the server binds a routable interface, the entire
   authentication surface is network-exposed.

2. **Unauthenticated → authenticated application zone** — crossed at the
   pre-auth routes `/login`, `/setup`, `/forgot` (`Access.ALWAYS`). Beyond this
   boundary a 128-bit session token maps to `(name, role)` in the in-memory
   `web_state.SESSIONS`. Enforced by [auth_module](entities/auth_module.md) and
   [web_request_handler](entities/web_request_handler.md).

3. **Operator → admin privilege** — role separation (`operator` vs `admin`)
   enforced at the HTTP layer via `Access.ADMIN` + `is_admin`, plus a "sudo"
   password re-entry (2 h window) for account mutations. Operator forms are
   confined by `operator_form` (admin-only fields stripped, DB pinned).

4. **In-memory/privileged logic → on-disk state** — `users.json`,
   `settings.ini` (incl. SQL password), `license.lic`, `license_state.json`,
   `machine_id.json`, `.dev_key`. These files are OS-user-writable; their only
   integrity/confidentiality controls are
   [secret_module](entities/secret_module.md) (DPAPI on Windows, repeating-key
   XOR on non-Windows) and signatures/HMACs in
   [license_module](entities/license_module.md). The at-rest layer is weak on
   non-Windows (CWE-327) and the anti-rollback HMAC key is user-derivable
   (CWE-807).

5. **Application → external SQL Server (Condmaster)** — a read-only data source
   ([sql_source](entities/sql_source.md)). Request-derived values cross this
   boundary only as bound ODBC parameters; query templates are shipped and
   filtered by `check_read_only`. A residual ODBC connection-string injection
   exists via unbraced `SERVER=`/`DATABASE=`, but requires admin-controlled
   config. `TrustServerCertificate=yes` disables DB TLS cert validation.

6. **Vendor (offline signer) → application** — the vendor issues Ed25519-signed
   install/reset certificates bound to a machine code. Uploaded `license.lic` /
   reset-cert bytes are attacker-supplied files; integrity rests entirely on the
   embedded public key verification plus machine binding
   ([license_module](entities/license_module.md)).

## Threat Actors & Vectors

- **Unauthenticated Network Attacker (conditional).** If the server binds a
  routable interface rather than loopback (an assumption not enforced in code —
  see CWE-287 client-address trust), this actor can reach every `Access.ALWAYS`
  route: `/login` (no lockout/rate-limiting, 6-char minimum policy — online
  guessing), `/setup` (safe only while `needs_setup()` is true), and `/forgot`
  (gated by vendor certificate verification). Primary boundary: zone 1 → zone 2.

- **Unauthenticated Loopback Attacker / Malicious Local Process.** Any process
  or user on the host can reach the local HTTP server and all pre-auth routes.
  Lack of a per-request CSRF token means CSRF protection relies solely on
  `SameSite=Strict`; any cross-site/embedded relaxation re-opens state-changing
  POSTs (CWE-352 context).

- **Authenticated Operator (privilege escalation).** An operator attempts to
  reach admin-only report fields or arbitrary DB selection; confined by
  `operator_form` and `Access.ADMIN`/sudo re-auth. Target boundary: zone 3.

- **Malicious Local User (at-rest tampering / license evasion).** A user with
  read/write access to the install/state folders. On non-Windows this user can
  decrypt and tamper with `users.json` and the stored SQL password (XOR key
  sits next to the ciphertext, no MAC — CWE-327), and can forge
  `license_state.json` by recomputing the HMAC key from the user-visible machine
  code (CWE-807). Combined with clock manipulation this defeats trial/license
  expiry (CWE-367). Target boundary: zone 4.

- **Malicious Certificate / License Supplier.** Supplies crafted `license.lic`
  or reset-cert bytes via file dialog or `POST /forgot`. Contained by Ed25519
  signature verification, machine binding, strict payload validation, and
  serial-replay blocking. Target boundary: zone 6.

- **Compromised/Malicious DB Admin Config.** Controls `settings.ini`
  server/database names; could inject extra ODBC keywords via unbraced
  `SERVER=`/`DATABASE=` (hardening, low severity). Target boundary: zone 5.

## High-Risk Assets

**Data assets**
- **Account store** (`users.json`): role grants + PBKDF2 hashes/salts.
  Confidentiality and integrity depend on `secret.protect`; weak on non-Windows
  (CWE-327). A legacy *unsealed* `users.json` is still accepted by `auth.load`
  (CWE-287), undermining the at-rest integrity assumption.
- **SQL Server password** (`settings.ini` `密码密文`): same at-rest weakness on
  non-Windows; legacy plaintext `密码` read as-is on backward-compat path.
- **Condmaster DB contents**: read-only exposure; protected by parameterisation
  and the read-only allow-list guard.

**Execution privilege / access-control assets**
- **Admin authority** over account management and the admin-reset flow. Guarded
  by sudo re-auth and vendor-signed `reset_admin` certificates.
- **Authentication gate itself** — no login rate-limiting/lockout and a 6-char
  minimum make online password guessing feasible, especially if network-exposed.

**Licensing / entitlement assets**
- **Trial/license expiry enforcement**: relies on the local system clock
  (CWE-367) with an anti-rollback watermark whose HMAC key is derived from the
  user-visible machine code (CWE-807) — forgeable on non-hardened storage,
  making expiry bypassable end-to-end.

**Availability targets (Availability Tiers)**
- The application is a **single-user desktop tool** with no documented HA/uptime
  SLA, no systemd/kubernetes/load-balancer config in the audited scope.
  **Overall availability tier: `LOW_CRITICALITY` → `STANDARD`.** Disruption of a
  single analyst's report-generation session is an annoyance, not a 24/7
  operational outage; there is no `CRITICAL` availability target.
  Robustness features (atomic writes `atomic.write_atomic`, damaged-file
  quarantine `set_aside` → `<name>.bad`, connection retry, graceful "closing"
  503) prioritise never-crash behaviour; note the **security trade-off** that a
  damaged/deleted state file silently falls back to defaults rather than failing
  closed (relevant to the account store and license state).

## Vulnerability Classes Mapped to This Codebase

- **CWE-287 / CWE-306 — Authentication & Access Control**
  ([auth_module](entities/auth_module.md),
  [web_request_handler](entities/web_request_handler.md)): controls largely
  sound; residual pre-auth/legacy-unsealed-store acceptance, no CSRF token
  (SameSite-only), weak 6-char policy with no lockout, and unenforced
  localhost-only binding.
- **CWE-327 — Broken/Risky Crypto** ([secret_module](entities/secret_module.md)):
  non-Windows dev path uses repeating-key XOR with the key stored adjacent to
  the ciphertext and no MAC — obfuscation, not encryption; sealed blobs are
  malleable.
- **CWE-807 — Reliance on a User-Visible Value for Integrity**
  ([license_module](entities/license_module.md)): anti-rollback watermark HMAC
  key derived from the displayed machine code; user can recompute and forge
  `license_state.json`.
- **CWE-367 — Clock/TOCTOU Trust** (auth.py, license.py): trial/license expiry
  trust the local clock; the sole watermark barrier is bypassable (esp. combined
  with CWE-807 on non-hardened storage).
- **CWE-89 — SQL Injection**: mitigated by parameterisation + read-only guard;
  residual admin-only ODBC connection-string injection via unbraced
  `SERVER=`/`DATABASE=`.
