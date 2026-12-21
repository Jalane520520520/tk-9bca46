# Reconnaissance Deliverable:

## 0) HOW TO READ THIS
This reconnaissance report provides a comprehensive map of the application's attack surface, with special emphasis on authorization and privilege escalation opportunities for the Authorization Analysis Specialist.

**Key Sections for Authorization Analysis:**
- **Section 4 (API Endpoint Inventory):** Contains authorization details for each endpoint - focus on "Required Role" and "Object ID Parameters" columns to identify IDOR candidates.
- **Section 6.4 (Guards Directory):** Catalog of authorization controls - understand what each guard means before analyzing vulnerabilities.
- **Section 7 (Role & Privilege Architecture):** Complete role hierarchy and privilege mapping - use this to understand the privilege lattice and identify escalation targets.
- **Section 8 (Authorization Vulnerability Candidates):** Pre-prioritized lists of endpoints for horizontal, vertical, and context-based authorization testing.

**How to Use the Network Mapping (Section 6):** The entity/flow mapping shows system boundaries and data sensitivity levels. Pay special attention to flows marked with authorization guards and entities handling PII/sensitive data.

**Priority Order for Testing:** Start with Section 8's High-priority horizontal candidates, then vertical escalation endpoints for each role level, finally context-based workflow bypasses.

## 1. Executive Summary

SPM (振动测量报告 / "Vibration Measurement Report") is a single-process Windows desktop reporting tool, NOT a conventional web application. It runs a Python 3.12 standard-library `http.server.ThreadingHTTPServer` bound exclusively to 127.0.0.1 (spm_report/web.py:84-86) and frames the UI inside a WebView2 (Edge Chromium) window via pywebview. Users authenticate as Admin or Operator, select a SQL Server database, machines and a reporting period, and the app renders Word (python-docx) and PDF (reportlab) reports from read-only factory vibration data. Accounts live in an at-rest-sealed users.json (PBKDF2-HMAC-SHA256); the SQL password is stored encrypted in settings.ini; an Ed25519-signed, machine-bound certificate gates runtime use. The CI target runs on mock data seeded with Admin "admin" and Operator "op".

Primary attack surface (all loopback-reachable, no framework middleware — everything hand-rolled): the login/setup/forgot authentication flow (POST /login, /setup, /forgot — the last being an UNAUTHENTICATED certificate-based admin password reset); the report pipeline (/devices, /estimate, /preview, /generate, /print, /quick/*, /download, /open, /picture, /demo) gated by a declarative Access-enum route table plus an operator_form field/DB-stripping layer and a per-file ownership registry (made_file); and the admin surface (/admin/*, /db/test, /db/save, /pictures, /pictures/upload). The most security-relevant primitives for downstream analysis are: (1) an authenticated-admin SSRF/outbound-connection primitive via /db/test and /db/save (arbitrary host/port fed into pyodbc.connect with TrustServerCertificate=yes, no allowlist); (2) ODBC connection-string injection via unescaped SERVER=/DATABASE= fields (sql.py:61-62); (3) absent browser security headers (no CSP/X-Frame-Options/X-Content-Type-Options) on data-bearing HTML combined with pervasive inline JS in a download-enabled WebView; and (4) a non-Windows XOR seal of users.json using a co-located .dev_key. The data-plane SQL queries are parameterized; no command injection, SSTI, LFI/RFI, or unsafe deserialization path was found reachable from the network interface.

## 2. Technology & Service Map

- **Frontend:** Server-rendered HTML emitted entirely via Python f-strings (NO template engine — no Jinja2/Mako). Near-universal manual output encoding via html.escape() and urllib.parse.quote(). Pervasive inline <script>/<style> blocks; large third-party JS libraries (IMask, Sortable) vendored inline as Python string constants (imask_js*.py, sortable_js*.py). Client runs inside a WebView2 (Edge Chromium) renderer via pywebview 6.2.1. Preview/device lists assigned via element.innerHTML (web_main_script.py:59,121-122). No frontend auth library — session is a plain HttpOnly cookie. No CSP or other browser security headers are set.
- **Backend:** Python 3.12 (pinned ==3.12.*). No web framework — raw stdlib http.server.ThreadingHTTPServer + BaseHTTPRequestHandler (web.py, web_handler.py). Handler composes mixins (RouteMixin, GetMixin, PostLoginMixin, PostReportMixin, PostAdminMixin). Declarative route table with Access enum (web_routes.py); RBAC enforced in web_dispatch.py. Auth: PBKDF2-HMAC-SHA256 (200k iters, 16-byte salt, hmac.compare_digest) in auth.py. Secret sealing: Windows DPAPI / non-Windows XOR fallback in secret.py. Licensing: Ed25519 (cryptography==50.0.2) machine-bound certs in license.py. DB: pyodbc==5.5.0 (ODBC Driver 17/18 for SQL Server), parameterized queries with a client-side read-only SQL allowlist (sources/sql.py, sources/sql_queries.py, queries.sql). Reports: python-docx==1.2.0, reportlab==5.1.2, pypdfium2==5.15.2. Printing via PowerShell/ShellExecuteW/Win32 GDI (argv lists, no shell). Native interop via pywin32==312, pythonnet==3.2.1.
- **Infrastructure:** No cloud, CDN, reverse proxy, container, or orchestration — a single-process desktop app. HTTP server binds ONLY to 127.0.0.1 on an OS-assigned port (written to 运行端口.txt); not remotely reachable. Single-instance control via a loopback UDP socket authenticated with a secrets.token_hex(24) token (desktop.py). Datastores are local files: at-rest-sealed users.json (+ mirror accounts.dat under ProgramData/LOCALAPPDATA), settings.ini (SQL host/port/user + encrypted password), license.lic + license_state.json (+ HKCU registry mirror for anti-rollback), local report output under the user's Documents\振动测量报告. The only external runtime dependency is an outbound ODBC/TDS connection to a factory SQL Server (ApplicationIntent=ReadOnly, TrustServerCertificate=yes disabling TLS validation). Build via PyInstaller + Inno Setup; CI on GitHub Actions (Linux+Windows matrix, Semgrep, Ruff security rules). CI target uses SPM_TEST_DATABASE=local mock data.

## 3. Authentication & Session Management Flow

- **Entry Points:** POST /login (web_post_login.py:49), POST /setup (first-run admin password, web_post_login.py:18), POST /forgot (UNAUTHENTICATED certificate-based admin password reset, web_post_login.py:33), GET /forgot page (web_get.py:36), GET /logout (web_get.py:28). All three POST entry points are Access.ALWAYS and run before the login gate (web_dispatch.py:56-59).
- **Mechanism:** Login flow (_post_login, web_post_login.py:49-78): (1) parse name=f['user'].strip(), pw=f['password']; (2) role = auth.verify(name, pw) — PBKDF2-HMAC-SHA256, 200k iters, per-user 16-byte salt, constant-time hmac.compare_digest (auth.py:122-134), returns role string or None -> 401 login_page on failure; (3) why = auth.check_access(name, first=True) -> 403 on trial-expiry/clock-skew; (4) tok = secrets.token_urlsafe(16) (~128-bit); (5) web_state.SESSIONS[tok] = (name, role); (6) body = main_page((name,role)); (7) Set-Cookie. Literal cookie (web_post_login.py:74): 's={tok}; HttpOnly; Path=/; Max-Age=2592000; SameSite=Strict' — HttpOnly+SameSite=Strict present, Secure ABSENT (acceptable over loopback HTTP), Max-Age=30 days. Per request: _tok() parses Cookie s= (web_handler.py:54), _user() looks up SESSIONS and re-runs auth.check_access() every request, evicting the session if access is revoked (web_handler.py:58-63). Setup (/setup) only works while auth.needs_setup() true; forgot (/forgot) verifies an Ed25519-signed single-use reset certificate via auth.reset_with_certificate.
- **Code Pointers:** spm_report/web_post_login.py (login/setup/forgot handlers + token mint + cookie), spm_report/web_handler.py:54-72 (_tok/_user/_sudo), spm_report/web_state.py:8-13 (SESSIONS, SUDO, SUDO_SECONDS=7200, KEEP_LOGIN_SECONDS=2592000), spm_report/auth.py:122-134 (verify), auth.py:206-246 (check_access), auth.py:248-274 (reset_with_certificate), spm_report/web_get.py:28-34 (logout).

### 3.1 Role Assignment Process

- **Role Determination:** Role is determined server-side post-authentication from the sealed account store. auth.verify() returns the stored role string (auth.py:142) which is placed verbatim into the in-memory session tuple SESSIONS[tok]=(name, role) at web_post_login.py:66. The role is never client-controlled; the client can only present a cookie token that maps to a server-side tuple.
- **Default Role:** 'operator'. New accounts default to role 'operator' (auth.set_password default, auth.py:110-116). Only two roles exist: 'admin' (roles.py:5) and 'operator' (roles.py:6).
- **Role Upgrade Path:** No web/API path to promote an account or mint a second admin. /admin/adduser hard-codes role='operator' (web_post_admin.py:194-195) and the trial branch forces operator (auth.py:177-179). /admin/save changes password/rename only and never passes a role arg to set_password, so role is never mutated. Admin accounts are created ONLY via first-run setup (auth.setup_admin, role='admin', one-time, guarded by needs_setup), the CLI 'python -m spm_report.auth init' (init_admin), or the reset certificate (which resets the EXISTING admin's password, not a new admin). Operator->admin elevation would require direct edit of the sealed users.json.
- **Code Implementation:** spm_report/roles.py:5-11 (ADMIN/OPERATOR constants, is_admin), spm_report/auth.py:104-120 (set_password role default), auth.py:159-183 (setup_admin/init_admin/add_trial), spm_report/web_post_admin.py:188-221 (adduser forces operator), web_post_admin.py:159-186 (save: no role change).

### 3.2 Privilege Storage & Validation

- **Storage Location:** Privileges live in-memory in a module-global dict web_state.SESSIONS: {token -> (name, role)} (web_state.py:10). The authoritative role for a request is user[1]. No role is stored in the cookie (the cookie holds only an opaque random token). The persistent source of truth is the at-rest-sealed users.json (role per user), re-read from disk on every request via auth.check_access -> load() (auth.py:215).
- **Validation Points:** Centralized RBAC in RouteMixin (web_dispatch.py): _admits_get (GET, lines 22-32) and _admits (shared, lines 34-42) check the route's Access enum (ALWAYS/SIGNED_OUT/USER/ADMIN from web_routes.py). Unauthenticated -> login page/401; Operator hitting an ADMIN route -> route.denied page/403 via is_admin(user) (roles.py:9-11). For non-admin POSTs the form is additionally rewritten by operator_form (web_routes.py:81-92) applied at web_dispatch.py:64-65 (strips admin fields, pins db). Object-ownership checks inside handlers: made_file (web_report.py:140-154) for /download and /open; /picture db confinement (web_get.py:72). Sudo window checked by _sudo (web_handler.py:68-72) for /admin/* mutations.
- **Cache/Session Persistence:** Sessions cached in-memory for the process lifetime; no server-side idle/absolute timeout — an entry persists until logout, process restart, or account rename/delete. Client cookie bounds it to 30 days (KEEP_LOGIN_SECONDS=2592000). auth.check_access re-reads users.json every request so role revocation/trial-expiry/rename/delete take effect immediately (session evicted in _user, web_handler.py:60). Sudo re-auth window SUDO_SECONDS=7200 (2h), keyed by token in web_state.SUDO, cleared only on logout. Process restart wipes SESSIONS, SUDO, and the made-file ownership registry.
- **Code Pointers:** spm_report/web_dispatch.py:22-42 (RBAC gates), web_dispatch.py:64-65 (operator_form), spm_report/web_routes.py:11-92 (Access enum, route table, operator_form), spm_report/web_handler.py:54-72 (_tok/_user/_sudo), spm_report/roles.py:9-11 (is_admin), spm_report/auth.py:206-246 (check_access), spm_report/web_report.py:140-154 (made_file ownership), spm_report/web_state.py:8-13.

### 3.3 Role Switching & Impersonation

- **Impersonation Features:** No impersonation / 'login as' / cross-user feature exists. Role is fixed at login from users.json and never mutated in-session; there is no way for an admin to assume another account's identity through the web interface.
- **Role Switching:** A time-boxed step-up re-authentication ('sudo') exists for destructive admin account operations. _post_admin (web_post_admin.py:135-147) requires re-entering the current admin password (confirm_pw -> auth.verify) before /admin/save, /admin/delete, /admin/adduser unless within an existing 2-hour window. On success SUDO[token]=clock()+SUDO_SECONDS (7200s); checked by _sudo (web_handler.py:68-72). This re-auths the SAME account (not a switch to another identity) and is NOT required for /db/* or /pictures/upload. SUDO is popped only on logout; stale SUDO entries are not cleared on rename/delete of the acting user.
- **Audit Trail:** None. No auth events are logged — there is NO log line for successful/failed login, logout, sudo grant/denial, account create/rename/delete, or password reset. The only logging facility (desktop.log_fault via web_handler._fault) records crashes/tracebacks only, scrubbed of user input. There is no tamper-evident security audit log or alerting.
- **Code Implementation:** spm_report/web_post_admin.py:130-147 (sudo re-auth enforcement), spm_report/web_handler.py:68-72 (_sudo check), spm_report/web_state.py:11-12 (SUDO dict, SUDO_SECONDS=7200), spm_report/web_get.py:28-34 (logout clears SUDO).

## 4. API Endpoint Inventory

| Method | Endpoint Path | Required Role | Object ID Parameters | Authorization Mechanism | Description & Code Pointer |
| --- | --- | --- | --- | --- | --- |
| GET | / | user | None | Access.USER (MAIN_PAGE catch-all for any unknown GET path) | Main report-builder page; role-branched content. (web_get.py:108 (_get_main)) |
| GET | /admin | admin | edit, del | Access.ADMIN (else 403 NO_ACCOUNT_RIGHT); sudo state passed to view | Account management page (edit/delete dialogs). (web_get.py:91) |
| POST | /admin/adduser | admin | name, trial | Access.ADMIN + sudo re-auth; bad_name check; role forced to operator; TRIAL_CHOICES whitelist | Create an operator or trial-operator account (cannot create admin). (web_post_admin.py:130 (_post_admin)) |
| POST | /admin/delete | admin | name | Access.ADMIN + sudo re-auth; cannot delete self; evicts deleted user's sessions | Delete an account. (web_post_admin.py:130 (_post_admin)) |
| POST | /admin/save | admin | name, newname | Access.ADMIN (/admin/ prefix) + sudo re-auth (confirm_pw); evicts sessions on rename | Rename an account / set its password (min 6). (web_post_admin.py:130 (_post_admin)) |
| GET | /db | admin | None | Access.ADMIN (else 403 NO_DB_RIGHT) | Database connection settings page. (web_get.py:88) |
| POST | /db/save | admin | host, port, mode, auth, user | Access.ADMIN; requires prior matching /db/test result (409 otherwise); NO sudo required | Persists SQL connection settings to settings.ini (persisted SSRF). (web_post_admin.py:72 (_post_db)) |
| POST | /db/test | admin | host, port, mode, auth, user | Access.ADMIN (else 403 NO_DB_RIGHT); result cached in DB_TESTED[token]; NO sudo required | Tests a SQL Server connection to admin-supplied host/port (SSRF primitive). (web_post_admin.py:72 (_post_db)) |
| GET | /demo | user | None | Access.USER; output registered to caller via register_made | Builds a demo report then 302 redirects to /download?f=. (web_get.py:102) |
| POST | /devices | user | db, selection_db, machine, item | Access.USER; non-admin form stripped + db pinned by operator_form; th_all admin-only | Returns device/item lists for a selected database (JSON). (web_post_report.py:82) |
| GET | /download | user | f | Access.USER + os.path.basename + made_file ownership registry (owner==user) | Streams a report file the caller generated (.docx/.pdf). (web_get.py:39) |
| POST | /estimate | user | db, machine, item | Access.USER; operator_form for non-admin | Estimates report size/page count (JSON). (web_post_report.py:119 (_post_preview)) |
| GET | /forgot | anon | None | Access.SIGNED_OUT | Certificate-based password-reset page (upload reset cert). (web_get.py:36) |
| POST | /forgot | anon | cert | Access.ALWAYS; Ed25519-signed single-use reset certificate (machine-bound, reset_used serial list) | UNAUTHENTICATED certificate-based admin password reset. (web_post_login.py:33) |
| POST | /generate | user | db, fmt, fname, outdir | Access.USER; operator_form strips admin fields & pins db; output registered to caller | Generates a Word/PDF report file to disk. (web_post_report.py:129) |
| POST | /login | anon | user | Access.ALWAYS; auth.verify (PBKDF2) + check_access; mints session cookie | Authenticates and creates a session. (web_post_login.py:48) |
| GET | /logout | anon | None | Access.ALWAYS; clears caller's own session | Pops SESSIONS+SUDO for the cookie token and expires cookie. (web_get.py:28) |
| POST | /open | user | f | Access.USER + os.path.basename + made_file ownership (owner==user) + suffix allowlist | Opens a caller-owned generated report locally. (web_post_report.py:267) |
| POST | /pickdir | user | dir | Access.USER; dir used only as Tk dialog initialdir | Native folder-picker for output directory (JSON). (web_post_report.py:263) |
| GET | /picture | user | m, db | Access.USER; non-admin db forced to operator_db().name, admin may pass arbitrary db | Serves a machine's picture image (Cache-Control: no-store). (web_get.py:62) |
| GET | /pictures | admin | None | Access.ADMIN (is_admin else 403 NO_PICTURE_RIGHT) | Measurement-point picture management page. (web_get.py:59) |
| POST | /pictures/upload | admin | machine, db | Access.ADMIN (else 403); ext allowlist + image magic-byte decode + 15MB cap; _safe filename | Uploads a machine's measurement-point picture (multipart). (web_post_admin.py:45) |
| GET | /ping | anon | None | None (Access.ALWAYS) | Liveness probe; returns fixed token 'SPMReport-running'. (web_get.py:25) |
| POST | /preview | user | db, seq, machine, item | Access.USER; operator_form for non-admin; saves newest-seq selection | Builds preview HTML and remembers selection (JSON). (web_post_report.py:119 (_post_preview)) |
| POST | /print | user | db, printer, machine, item | Access.USER; operator_form; printer validated against printers() allowlist | Generates a PDF and sends it to a printer. (web_post_report.py:239) |
| POST | /quick/print | user | i, printer | Access.USER; non-admin db forced to operator_db; index bounds-checked; printer allowlist | Generates and prints a saved quick report by index. (web_post_report.py:163) |
| POST | /quick/save | user | cards | Access.USER; operator_form; json schema check + clean_card + MAX_CARDS cap | Saves quick-report cards (JSON array). (web_post_report.py:147) |
| POST | /setup | anon | None | Access.ALWAYS; only effective while auth.needs_setup() (first-run) | Sets the initial admin password (min 6 chars). (web_post_login.py:18) |

## 5. Potential Input Vectors for Vulnerability Analysis

- **URL Parameters:**
  - ?f= (download filename) @ web_get.py:44 — os.path.basename + made_file ownership+suffix guard (strong)
  - ?m= (machine number) @ web_get.py:64 — membership-validated against list_machines, _safe()-encoded for filenames (not string-sanitized)
  - ?db= (database) @ web_get.py:66 — honored ONLY for admin; forced to operator_db().name for operators; NOT validated against list_databases() before _connect -> flows raw into ODBC DATABASE= (sql.py:62) [ODBC connection-string injection candidate, admin-only]
  - ?edit= (admin edit target username) @ web_get.py:92 — dict key, html.escape on render; '+' = add-user form
  - ?del (presence flag) @ web_get.py:94 — boolean presence only
- **POST Body Fields (JSON/Form):**
  - user @ web_post_login.py:50 — .strip(); dict key into store (constant-time verify)
  - password @ web_post_login.py:52 — PBKDF2 verify, never stored/logged; no rate limiting
  - new / confirm @ web_post_login.py:22-30 (setup) & :38 (forgot) — len>=6, equality check
  - cert (file) @ web_post_login.py:37 — Ed25519 signature + machine binding + single-use serial verified before trust (auth.py:248-274)
  - db @ web_post_report.py:87,130,240 — validated against list_databases(); pinned by operator_form for non-admins; raw into ODBC DATABASE=
  - selection_db @ web_post_report.py:88 — string compare only
  - machine (multi) @ web_form.py:72 — filtered against list_machines
  - item (multi) @ web_form.py:73 — filtered against measurement_items
  - period/date_from/date_to/time_from/time_to/with_time @ web_form.py:66-71 -> report_request.py:72 — strict regex + range validation (dates.py:14,21)
  - decimals @ web_form.py:134 — whitelist 0/2; admin-only (stripped for operators)
  - th_all (JSON) @ web_form.py:168 — json.loads try/except, isinstance dict, key [:128] truncation, clean_thresholds strict decimal; admin-only
  - th_for / th|<label>|<level> @ ui_settings.py:195-207 — iterates fixed label/level list, parse_number; admin-only
  - title @ web_form.py:221 / web_preview.py:120 — clean_title strips control chars; admin-only
  - fmt @ web_report.py:47 — =='pdf' whitelist
  - fname @ web_report.py:51 -> output.clean_name:22 — BAD_CHARS stripped, ext stripped, [:80] truncation (no traversal)
  - outdir @ web_report.py:49 -> output.out_folder:27 — must be absolute+existing dir (bounded write-location primitive)
  - seq @ web_post_report.py:39,54 — isdigit() guard
  - cards (JSON) @ web_post_report.py:149 — json.loads, isinstance list, clean_card deep sanitize + length caps, MAX_CARDS=30
  - i (card index) @ web_post_report.py:165 — isdigit() + bounds check
  - printer @ web_post_report.py:198,230,248 -> output.print_to:194 — must be in printers() allowlist; passed via env var SPM_PRN / ShellExecuteW param (no shell)
  - dir @ web_post_report.py:264 -> output.pick_folder:214 — isdir check, Tk initialdir only
  - machine / db (picture upload) @ web_post_admin.py:46-49 — machine_db membership-validated, _safe()-encoded
  - picture (file) @ web_post_admin.py:47-65 — ext allowlist (render_word.py:148) + DocxImage.from_blob magic-byte decode + 15MB cap
  - host (主机) @ web_admin.py:167 -> config.server_string -> sql.py:61 — only non-empty check; NO host/IP allowlist, flows raw into ODBC SERVER= [SSRF + ODBC injection candidate, admin-only]
  - port (端口) @ web_admin.py:171 -> sql.py:61 — NOT numeric-validated; free text into server_string/settings.ini
  - mode (模式) @ web_admin.py:166 — whitelist 远端/本机
  - auth (登录方式) @ web_admin.py — whitelist windows/sql; windows -> Trusted_Connection=yes (NTLM-relay risk via SSRF)
  - user (DB login 账号) @ web_admin.py:172 — .strip() only, persisted to settings.ini
  - password (DB) @ web_admin.py:173 — passthrough, encrypted at rest (config.py:131); UID/PWD brace-escaped via _odbc_value
  - confirm_pw (sudo re-auth) @ web_post_admin.py:136 — auth.verify re-check
  - name / newname @ web_post_admin.py:160-161 — .strip(), bad_name (len<=30, no ctrl chars), existence/self checks, html.escape on render
  - new / password (account) @ web_post_admin.py:163,202 — len>=6 check
  - trial @ web_post_admin.py:208-210 — isdigit() + TRIAL_CHOICES whitelist
- **HTTP Headers:**
  - Cookie: s=<token> @ web_handler.py:54 (_tok) — http.cookies.SimpleCookie parse; opaque dict key into web_state.SESSIONS; no deserialization
  - Content-Length @ web_handler.py:101 — int() parse; NO body-size cap (rfile.read(n) buffers full body -> memory-DoS on loopback)
  - Content-Type @ web_handler.py:103-106 — startswith('multipart/form-data') branch; boundary fed to email.BytesParser
  - X-Inline @ web_handler.py:94,143,177 — presence flag only (selects JSON vs HTML reply); set by the app's own upload fetch
  - Host @ not read by app code — no vhost/Host validation (contributes to DNS-rebinding exposure given browser-reachable loopback bind)
- **Cookie Values:**
  - s (session token) @ web_handler.py:54-63 — secrets.token_urlsafe(16) opaque random token; used only as a dict key into SESSIONS/SUDO/DB_TESTED; HttpOnly+SameSite=Strict, no Secure (loopback HTTP); 30-day Max-Age; _user() re-runs auth.check_access each request and evicts on revocation

## 6. Network & Interaction Map

### 6.1 Entities

| Title | Type | Zone | Tech | Data | Notes |
| --- | --- | --- | --- | --- | --- |
| LocalProcess | ExternAsset | Internet | Any local process/browser on 127.0.0.1 | Tokens | Threat actor surface: any local user/process can reach the loopback port; a malicious web page may attempt DNS-rebinding/CSRF against the admin session (no Host check). |
| WebView2-Client | ExternAsset | Internet | WebView2 (Edge Chromium) via pywebview 6.2.1; inline JS (IMask, Sortable) | PII, Tokens, Public | The intended client renderer; executes server-rendered HTML with pervasive inline scripts. Download-enabled. No CSP. Assigns server HTML via innerHTML (web_main_script.py:59,121-122). |
| SPM-HTTPServer | Service | App | Python 3.12 stdlib ThreadingHTTPServer + BaseHTTPRequestHandler | PII, Tokens, Secrets, Public | Monolith HTTP+RBAC+report engine. Binds ONLY 127.0.0.1 (web.py:84-86). No framework middleware; hand-rolled routing/escaping. No security headers. |
| LicenseStore | DataStore | Data | license.lic + license_state.json + HKCU registry mirror | Secrets | Ed25519-signed machine-bound cert; anti-rollback state (HMAC, max-date across file+registry). |
| ReportOutput | DataStore | Data | Local filesystem (Documents\振动测量报告) | Public | Generated Word/PDF reports tracked by in-memory ownership registry (made_file); only owner can download/open. |
| SettingsStore | DataStore | Data | settings.ini | Secrets | SQL host/port/user + encrypted SQL password (密码密文). Honors legacy plaintext 密码 for back-compat. |
| UsersStore | DataStore | Data | Sealed users.json (+ mirror accounts.dat under ProgramData/LOCALAPPDATA) | PII, Secrets | PBKDF2-HMAC-SHA256 (200k) hashes+salts, roles, trial clock, reset_used serials. DPAPI-sealed on Windows; non-Windows XOR via co-located .dev_key (weak). |
| AdminConsole | AdminPlane | Admin | Same process; /admin, /db, /pictures routes | PII, Secrets, Tokens | Admin-only account/DB/picture management. Account mutations require 2h sudo re-auth; /db/test & /db/save do NOT require sudo. |
| FactorySQLServer | ThirdParty | ThirdParty | Microsoft SQL Server via pyodbc (ODBC Driver 17/18) | Public | External read-only data source. Host/port admin-configurable with NO allowlist; TrustServerCertificate=yes disables TLS validation. Not present in CI (mock data). |

### 6.2 Entity Metadata

| Title | Metadata |
| --- | --- |
| LocalProcess | Reach: 127.0.0.1:<ephemeral port> (运行端口.txt); Origin-check: SameSite=Strict only; no CSRF token |
| WebView2-Client | Navigates: Hardcoded http://127.0.0.1:<port>/ (desktop.py:415); External-links: OPEN_EXTERNAL_LINKS_IN_BROWSER=False (desktop.py:428); Cookie: s= HttpOnly SameSite=Strict (JS cannot read) |
| SPM-HTTPServer | Bind: 127.0.0.1 only (web.py:84-86); Routing: Declarative Access-enum table (web_routes.py); RBAC: web_dispatch.py _admits/_admits_get; Sessions: in-memory SESSIONS/SUDO dicts (web_state.py) |
| LicenseStore | Verify: Ed25519 against embedded PUBLIC_KEY_B64 (license.py:21,180-195); Binding: SHA256(MachineGuid+hardware UUID); Anti-rollback: HMAC state in file+ProgramData+HKCU |
| ReportOutput | Engine: Local files .docx/.pdf; Ownership: web_state.STATE['made'] {link->Made(path,owner)}; Guard: made_file owner==user + basename + suffix (web_report.py:140-154) |
| SettingsStore | Engine: INI file; Secret: 密码密文 via secret.protect (config.py:131); Writer: config.save_db_settings (/db/save) |
| UsersStore | Engine: JSON file, sealed blob; Seal: secret.protect DPAPI / XOR (secret.py); Consumers: auth.py load/save (re-read every request) |
| AdminConsole | Routes: /admin/*, /db/test, /db/save, /pictures, /pictures/upload; Guard: Access.ADMIN + is_admin; sudo for /admin/*; Audit: None (no auth-event logging) |
| FactorySQLServer | Driver: ODBC Driver 18/17 for SQL Server (sql.py:40-52); Conn: pyodbc.connect (sql.py:97) ApplicationIntent=ReadOnly; TLS: TrustServerCertificate=yes (sql.py:71) — no cert validation |

### 6.3 Flows (Connections)

| FROM → TO | Channel | Path/Port | Guards | Touches |
| --- | --- | --- | --- | --- |
| AdminConsole → FactorySQLServer | TCP | host,port (admin-supplied) TDS/1433 + UDP 1434 | authz:admin | Secrets, Public |
| AdminConsole → SettingsStore | File | settings.ini | authz:admin, dpapi-seal | Secrets |
| LocalProcess → SPM-HTTPServer | HTTP | :<ephemeral> /ping, /* (any local process) | loopback-only | Tokens |
| SPM-HTTPServer → FactorySQLServer | TCP | settings.ini host,port TDS | readonly-allowlist | Public |
| SPM-HTTPServer → LicenseStore | File | license.lic / license_state.json / HKCU | ed25519-verify, machine-binding | Secrets |
| SPM-HTTPServer → ReportOutput | File | Documents\振动测量报告 *.docx/*.pdf | auth:session, ownership:made_file | Public |
| SPM-HTTPServer → UsersStore | File | users.json (sealed) | dpapi-seal | PII, Secrets |
| WebView2-Client → AdminConsole | HTTP | :<ephemeral> /admin/*, /db/*, /pictures | auth:session, authz:admin, sudo:reauth | PII, Secrets, Tokens |
| WebView2-Client → SPM-HTTPServer | HTTP | :<ephemeral> / (login, report, download) | loopback-only, auth:session, samesite-strict | PII, Tokens, Public |

### 6.4 Guards Directory

| Guard Name | Category | Statement |
| --- | --- | --- |
| auth:session | Auth | Requires a valid session token cookie 's' mapping to a server-side SESSIONS entry; re-validated via auth.check_access every request (web_handler.py:58-63). |
| authz:admin | Authorization | Route declares Access.ADMIN; is_admin(user) must be true or the request is denied with 403 (web_dispatch.py:40-42). |
| readonly-allowlist | Authorization | All SQL statements pass check_read_only() (SELECT/WITH allowlist + keyword blocklist) before execution; queries are parameterized (sql_queries.py, sql.py:160). |
| sudo:reauth | Authorization | Destructive /admin/* account operations require a fresh password re-confirmation granting a 2-hour SUDO window (web_post_admin.py:135-147). |
| dpapi-seal | Env | At-rest secrets (users.json, SQL password) are sealed with Windows DPAPI (user+machine bound); non-Windows falls back to weak XOR against a co-located .dev_key. |
| machine-binding | Env | License/reset certs are bound to SHA256(MachineGuid+hardware UUID); a cert for another machine is rejected. |
| loopback-only | Network | The HTTP server binds exclusively to 127.0.0.1 (web.py:84-86), so it is reachable only from the local machine, not off-box. |
| ownership:made_file | ObjectOwnership | Download/open are restricted to files in the in-memory registry owned by the requesting user, basename-forced and .docx/.pdf-only (web_report.py:140-154). |
| ed25519-verify | Protocol | License and reset certificates are Ed25519-signature verified against an embedded public key before any field is trusted (license.py:180-195). |
| samesite-strict | Protocol | Session cookie is SameSite=Strict (primary CSRF defense; no anti-CSRF tokens exist). |

## 7. Role & Privilege Architecture

### 7.1 Discovered Roles

| Role Name | Privilege Level | Scope/Domain | Code Implementation |
| --- | --- | --- | --- |
| anon | 0 | Global | No session; user=None. Access.ALWAYS/SIGNED_OUT routes in web_routes.py:30-45; gate in web_dispatch.py:34-39 |
| operator | 5 | Global (single-tenant; confined to admin-assigned database) | roles.py:6 OPERATOR='operator'; SESSIONS[tok]=(name,'operator') web_post_login.py:66; operator_form web_routes.py:81-92 |
| admin | 10 | Global (single admin per install) | roles.py:5 ADMIN='admin'; is_admin roles.py:9-11; SESSIONS[tok]=(name,'admin') |

### 7.2 Privilege Lattice

```
Privilege Ordering (→ means "can access resources of"):
anon(0) → operator(5) → admin(10)   [admin ⊃ operator ⊃ anon routes]   admin+sudo = admin within 2h re-auth window for /admin/* mutations

Parallel Isolation (|| means "not ordered relative to each other"):
No parallel/isolated roles — strictly linear. Exactly one admin per install (no web path to mint a second admin); operators are all equivalent and share the single admin-selected database (no per-operator data isolation beyond the made_file per-user report ownership registry). Single-tenant: no tenant/org boundary exists.
```

**Note:** Only step-up re-auth ('sudo') exists — same-identity 2-hour elevation for destructive /admin/* account operations (web_post_admin.py:135-147, web_state.SUDO/SUDO_SECONDS=7200). No impersonation / 'login as' feature. See set_authentication.role_switching_impersonation.

### 7.3 Role Entry Points

| Role | Default Landing Page | Accessible Route Patterns | Authentication Method |
| --- | --- | --- | --- |
| anon | /login (login page rendered by MAIN_PAGE/_admits when no session) | GET /ping, GET /logout, GET /forgot, POST /setup, POST /forgot, POST /login | None |
| operator | / (main report page, operator_db-scoped) | GET /, GET /download, GET /picture, GET /demo, POST /devices, POST /estimate, POST /preview, POST /generate, POST /quick/save, POST /quick/print, POST /print, POST /pickdir, POST /open | Session cookie (PBKDF2 password login) |
| admin | / (main report page, admin_page_db with full DB choice) | ALL operator routes, GET /admin, GET /db, GET /pictures, POST /admin/save, POST /admin/adduser, POST /admin/delete, POST /db/test, POST /db/save, POST /pictures/upload | Session cookie (PBKDF2 password login) + sudo re-auth for /admin/* mutations |

### 7.4 Role-to-Code Mapping

| Role | Middleware/Guards | Permission Checks | Storage Location |
| --- | --- | --- | --- |
| anon | Access.ALWAYS (pre-auth) / Access.SIGNED_OUT; _admits returns login page for anything requiring a user | route.access == Access.ALWAYS or SIGNED_OUT (web_dispatch.py:24,30,36) | No runtime state (no cookie / token not in SESSIONS) |
| operator | Access.USER gate (web_dispatch.py:36-39) + operator_form field-strip & db-pin (web_dispatch.py:64-65) + made_file ownership on download/open | bool(user) truthy for USER routes; not is_admin(user) -> operator_form applied; /picture db forced to operator_db().name (web_get.py:72) | In-memory SESSIONS tuple (name,'operator'); role sourced from sealed users.json |
| admin | Access.ADMIN gate requires is_admin(user) else 403 (web_dispatch.py:40-42); /admin/* additionally require _sudo() window (web_post_admin.py:135-147) | is_admin(user): user[1]=='admin' (roles.py:9-11); _sudo(): SUDO[tok] > clock() (web_handler.py:68-72) | In-memory SESSIONS tuple (name,'admin'); role sourced from sealed users.json; SUDO dict for step-up |

## 8. Authorization Vulnerability Candidates

### 8.1 Horizontal Privilege Escalation Candidates

| ID | Priority | Endpoint Pattern | Object ID Parameter | Data Type | Sensitivity |
| --- | --- | --- | --- | --- | --- |
| AUTHZ-CAND-01 | High | GET /download?f={filename} | f | user_files | Access to report files generated by other users; mitigated by os.path.basename + made_file ownership check (entry.owner != user[0] -> None, web_report.py:151). Verify ownership check holds under link-name collisions (register_made ~N suffixing). |
| AUTHZ-CAND-02 | High | POST /open {f={filename}} | f | user_files | Opens another user's generated report locally; same made_file ownership guard (web_post_report.py:267-269). Re-verify owner check and suffix allowlist. |
| AUTHZ-CAND-03 | Medium | GET /picture?m={machine}&db={db} | db | user_data | Operator attempts to read pictures from a database other than their assigned one by forging ?db=; server overrides db to operator_db().name for non-admins (web_get.py:72). Confirm the override cannot be bypassed; within a DB any operator can read any machine picture (shared company data by design). |
| AUTHZ-CAND-04 | Medium | POST /quick/print {i={index}} | i | user_data | Card index into the caller's own quick.json; bounds-checked (int(i) < len(cards)). Cards are per-user state; verify no cross-user card access. |

### 8.2 Vertical Privilege Escalation Candidates

| ID | Target Role | Endpoint Pattern | Functionality | Risk Level |
| --- | --- | --- | --- | --- |
| AUTHZ-CAND-05 | admin | POST /admin/save, /admin/adduser, /admin/delete | Account management (create/rename/delete, password set). Operator->admin escalation target; gated by Access.ADMIN + sudo. Verify operator cannot reach via prefix routing or form tampering. | High |
| AUTHZ-CAND-06 | admin | POST /db/test and /db/save | Configure/test SQL Server connection (admin-supplied host/port -> pyodbc.connect). SSRF + ODBC-injection primitive. Note: these do NOT require sudo re-auth, only Access.ADMIN. | High |
| AUTHZ-CAND-07 | admin | GET /admin, /db, /pictures | Admin management pages exposing accounts, DB settings, picture management. Verify operator gets 403, not content. | Medium |
| AUTHZ-CAND-08 | admin | POST /devices, /preview, /generate (admin-only fields) | Report fields title/decimals/th_all/th_for/th\|* are admin-only and stripped for operators via operator_form. Verify an operator cannot smuggle these fields or an arbitrary db past operator_form. | Medium |
| AUTHZ-CAND-09 | admin | POST /pictures/upload | Upload machine pictures (file write). Admin-only; verify Access.ADMIN gate holds for operators. | Medium |

### 8.3 Context-Based Authorization Candidates

| ID | Workflow | Endpoint | Expected Prior State | Bypass Potential |
| --- | --- | --- | --- | --- |
| AUTHZ-CAND-10 | Sudo step-up for admin actions | POST /admin/* | Valid 2h SUDO window granted by prior confirm_pw re-auth (SUDO[token] > now) | Within the 2h window any /admin/* mutation proceeds without re-prompt; a stolen/CSRF'd token during the window can perform admin account changes. SUDO not cleared on rename/delete of the acting user; confirm the window cannot be forged (keyed server-side by token). |
| AUTHZ-CAND-11 | DB test-then-save handshake | POST /db/save | A prior /db/test with identical host/port/auth values cached in DB_TESTED[token] | save refused with 409 unless tested values match (web_post_admin.py:112-120); prevents saving an untested connection but both steps are reachable by any admin without sudo — enables persisted SSRF target. |
| AUTHZ-CAND-12 | Certificate password reset | POST /forgot | Possession of a valid Ed25519-signed, machine-bound, single-use reset certificate (serial not in reset_used) | Unauthenticated state-changing endpoint that resets the ADMIN password. Bypass requires forging/replaying a cert; replay blocked via reset_used serial list (auth.py:258-273). Check: a serial=None cert could poison/collide the replay list; a password reset does NOT evict existing admin sessions. |
| AUTHZ-CAND-13 | First-run setup | POST /setup | auth.needs_setup() true (no admin account, no .installed mark, no mirror) | If needs_setup() could be made true again (e.g. deleting/renaming the store) an attacker could re-run setup to set a new admin password. _post_setup re-checks needs_setup() (web_post_login.py:19-20) so it is a no-op once set up; verify the needs_setup gate cannot be re-triggered via account deletion. |

## 9. Injection Sources (Command Injection, SQL Injection, LFI/RFI, SSTI, Path Traversal, Deserialization)

### Command Injection
*(scanned, no sources of this kind found)*

### SQL Injection
- **pyodbc.connect (ODBC connection-string interpolation)** at `spm_report/sources/sql.py:61 (SERVER={s.server}) built in connection_string(), reaches pyodbc.connect at sql.py:97` — ODBC connection-string injection, NOT classic data-plane SQLi. host (主机) from POST /db/test & /db/save (web_admin.py:167 -> config.server_string config.py:102 -> Settings.server) is interpolated RAW into SERVER= with no _odbc_value bracing (UID/PWD are braced at sql.py:67-68, SERVER/DATABASE are not). A ';' injects arbitrary ODBC keywords. Admin-only. Also the core SSRF primitive (arbitrary host:port).
- **pyodbc.connect (ODBC connection-string interpolation)** at `spm_report/sources/sql.py:62 (DATABASE={database}) built in connection_string(), reaches pyodbc.connect at sql.py:97` — DATABASE= interpolated RAW. db reachable via GET /picture?db= (admin branch, web_get.py:66), POST /devices/generate/print/preview db field. db is NOT validated against list_databases() before _connect for the /picture path, so a ';' injects ODBC keywords. Operators are pinned to operator_db() so this is admin-only (or operator confined to assigned DB).
- **cur.execute** at `spm_report/sources/sql.py:160 cur.execute(sql, params)` — Data-plane queries are MITIGATED: query text is static from queries.sql (only ? placeholders), user values passed as params tuple; check_read_only() allowlist enforced before execute. Listed for completeness as the DB query sink to confirm no f-string SQL concatenation exists.

### LFI/RFI
*(scanned, no sources of this kind found)*

### Path Traversal
- **Path.read_bytes / open_file** at `spm_report/web_report.py:140-154 (made_file) consumed by web_get.py:44-48 (/download) and web_post_report.py:267 (/open)` — MITIGATED: ?f= / f= run through os.path.basename, then made_file re-checks name==basename, requires a registered link owned by the user, and enforces .docx/.pdf suffix. No raw filesystem lookup. Listed as the path-traversal surface to re-test.
- **report file write (output.target_path)** at `spm_report/web_report.py (outdir via output.out_folder output.py:27; fname via output.clean_name output.py:22) from POST /generate` — MITIGATED-but-residual: fname BAD_CHARS stripped + [:80]; outdir must be an absolute EXISTING directory. No traversal, but an authenticated user can direct a sanitized-name .docx/.pdf into any existing writable absolute directory (bounded arbitrary-write-location primitive). Worth downstream review.
- **write_atomic / picture path build** at `spm_report/render_word.py:151 (_safe) / :270 (save_picture write_atomic) from POST /pictures/upload and GET /picture` — MITIGATED: machine_no and db are urllib.parse.quote-encoded via _safe (safe=''), so / \ : .. are percent-encoded; machine must exist in a readable DB. Extension allowlist + image magic-byte decode + 15MB cap on upload.

### SSTI
*(scanned, no sources of this kind found)*

### Deserialization
*(scanned, no sources of this kind found)*
