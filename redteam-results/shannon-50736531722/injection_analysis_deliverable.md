# Injection Analysis Report

## 1. Executive Summary

Three high-confidence ODBC connection-string injection vulnerabilities were identified, all stemming from raw f-string interpolation of the SERVER= and DATABASE= keywords in spm_report/sources/sql.py:62-63 (connection_string). The SERVER= path (host/port) is additionally a server-side request forgery (SSRF) primitive because pyodbc.connect dials the attacker-supplied host:port synchronously. All three are reachable and were confirmed exploitable over the external target URL using the provided admin session. The classic data-plane SQL queries (cur.execute) are safe (static named queries + bound ? params + read-only allowlist), and the other focus files (license.py, auth.py, secret.py) contain no externally reachable injection sinks.

## 2. Dominant Vulnerability Patterns

### Pattern 1: Selective ODBC Keyword Escaping (SERVER/DATABASE left raw)
- **Description:** connection_string() brace-escapes only UID= and PWD= via _odbc_value() (sql.py:66), while SERVER= (sql.py:62) and DATABASE= (sql.py:63) are interpolated via raw f-strings with no escaping. A ';' in either value injects arbitrary ODBC keywords into the connection string.
- **Implication:** An authenticated admin can append arbitrary ODBC keywords (e.g. alternate Driver, APP, or auth-mode keywords) and point the TDS connection at any host:port — enabling SSRF, NTLM-relay via Trusted_Connection, and connection hijacking against internal services.
- **Representative Findings:** `INJ-VULN-01`, `INJ-VULN-02`, `INJ-VULN-03`

### Pattern 2: Missing Database-Name Whitelist on Secondary Paths
- **Description:** The report pipeline (/generate,/preview,/print,/quick/print) enforces `db not in src.list_databases()` at web_form.py:103, but /devices (web_post_report.py:85) and the admin branch of GET /picture (web_get.py:64 -> machine_db web_dbchoice.py:74) pass db straight to list_machines()/_connect() with no membership check — and /picture even tries the attacker value first.
- **Implication:** The same whitelist that blocks DATABASE= injection on the main report flow is absent on two sibling endpoints, giving an admin an unvalidated path to the raw DATABASE= slot.
- **Representative Findings:** `INJ-VULN-02`, `INJ-VULN-03`

### Pattern 3: Missing Input Validation on Host/Port (SSRF enabler)
- **Description:** db_values() applies only .strip() and a non-empty check to host (web_admin.py:166, web_post_admin.py:80) and no numeric validation at all to port (web_admin.py:169). server_string() then concatenates them raw into Settings.server.
- **Implication:** There is no allowlist of permitted SQL hosts and no numeric constraint on the port, so host and port are fully attacker-controlled free-text that both reaches the SERVER= injection slot and drives the outbound SSRF connection.
- **Representative Findings:** `INJ-VULN-01`

## 3. Strategic Intelligence for Exploitation

### Defensive Evasion (WAF Analysis)
Not applicable — no WAF observed. The application is a hand-rolled Python stdlib ThreadingHTTPServer with no framework middleware, no input filtering layer, and no security headers. The only relevant filter on injectable fields is _odbc_value() (sql.py:53-56) which is applied ONLY to UID/PWD, not to SERVER/DATABASE. The read-only SQL allowlist check_read_only() guards the data-plane query sink but has no bearing on the connection-string injection sinks. Endpoints are admin-gated (Access.ADMIN enforced at web_dispatch.py:33-41); the provided admin credentials satisfy this. /db/test and /db/save do NOT require the sudo step-up.

### Error-Based Injection Potential
The connection-string injection is control-plane (ODBC DSN) rather than data-plane SQL, so classic error-based SQLi against table data does not apply. However, POST /db/test is an ideal oracle: it synchronously calls pyodbc.connect (sql.py:95) and returns connection outcome/error text to the page, which leaks ODBC driver errors, host-reachability, and SQL Server @@VERSION on success (sql.py check()). This makes /db/test a strong error/response-based oracle for both validating ODBC keyword injection and performing SSRF port/host probing. The /devices and /picture DATABASE= paths swallow DbError (web_dbchoice.py machine_db try/except) so they are more blind, but the connection attempt still fires.

### Confirmed Database Technology
Microsoft SQL Server via pyodbc 5.5.0 using ODBC Driver 18/17 for SQL Server (sql.py:39-51 _pick_driver). Connection uses ApplicationIntent=ReadOnly and TrustServerCertificate=yes (TLS validation disabled, sql.py:68-69). No live SQL Server is present on the CI target (SPM_TEST_DATABASE=local mock data), so downstream exploitation of the connection-string/SSRF primitive will not reach a real DB on CI, but the injectable DSN construction is fully present and reachable. The injection class is ODBC connection-string injection (SERVER=/DATABASE=), not data-plane T-SQL; the data-plane queries themselves are parameterized and safe.

## 4. Vectors Analyzed and Confirmed Secure

| Source | Endpoint/File Location | Defense Mechanism | Verdict |
| --- | --- | --- | --- |
| auth (DB login method) | spm_report/web_admin.py:170 | Whitelist to {windows, sql} | SAFE |
| cert (password-reset certificate) | spm_report/license.py:544-549 | Ed25519 signature verification before any cert field is trusted; machine-binding and single-use serial checks; only serial used downstream as a JSON list value (auth.py:254-272) | SAFE |
| Data-plane query values (machine no, time ranges, assignment, title) | spm_report/sources/sql.py:162 | Static named queries loaded from queries.sql with ? placeholders; user values passed as a params tuple to cur.execute(sql, params); check_read_only() allowlist enforced before execution (sql.py:121,135) | SAFE |
| db (operator requests, all endpoints) | spm_report/web_routes.py:76-89 | operator_form force-pins db to a validated operator_db() name for all non-admin POSTs (web_dispatch.py:64-65); GET /picture pins non-admins inline (web_get.py:64) | SAFE |
| db (report generation) | spm_report/web_form.py:103 | Whitelist membership check `db not in src.list_databases()` before db reaches list_machines/_connect; applies to /generate, /preview, /print, /quick/print | SAFE |
| mode (DB connection mode) | spm_report/web_admin.py:165 | Whitelist to {远端, 本机} | SAFE |
| password (SQL login PWD) | spm_report/sources/sql.py:66 | Brace-escaping via _odbc_value() (sql.py:53-56); also stored encrypted at rest | SAFE |
| sealed secret blobs (users.json / SQL password) | spm_report/secret.py:76-88 | unprotect() uses only base64 decode + DPAPI/XOR; output flows into json.loads (safe, non-code-executing); no pickle/yaml/marshal; .dev_key path uses a fixed constant filename | SAFE |
| user (SQL login UID) | spm_report/sources/sql.py:66 | Brace-escaping via _odbc_value() which wraps values containing ;{} or edge-space in braces and doubles internal } (sql.py:53-56) | SAFE |
| username (account create/rename/delete) | spm_report/auth.py:104-146 | Usernames used only as dict keys and json.dumps-serialized into the sealed store; never used as a filename, registry key, shell arg, or deserialization target; bad_name length/control-char check at web_post_admin.py | SAFE |

## 5. Analysis Constraints and Blind Spots

### No live SQL Server on CI target
The CI target runs with SPM_TEST_DATABASE=local mock data and no real Microsoft SQL Server backend. The ODBC connection-string injection / SSRF sinks are fully present and reachable in code and the /db/test endpoint processes requests (confirmed HTTP 200), but downstream exploitation cannot reach a real TDS endpoint on CI. Full impact (SSRF to internal services, NTLM relay, data-plane access) must be validated against a deployment with network egress and a reachable SQL Server.

### Loopback bind vs. exposed CI target
Source code binds the HTTP server to 127.0.0.1 only (web.py:84-86), implying no off-box reach in production. The CI target, however, is exposed at http://172.17.0.1:8766 and was confirmed externally reachable. Findings are marked externally_exploitable=true for the target as presented; in a true production desktop deployment the same flaws would require local-process access or a DNS-rebinding/CSRF vector (no Host header validation, SameSite=Strict cookie).

### Admin credential dependency
All three injection paths require an authenticated admin session (Access.ADMIN for /db/*; admin branch for /picture; admin-only unpinned db for /devices). The engagement provided valid admin credentials, so these are reachable, but an unauthenticated or operator-only attacker is force-pinned to validated databases by operator_form and cannot reach the raw SERVER=/DATABASE= slots.

### DRIVER= brace-escaping edge case not fully traced
DRIVER= (sql.py:61) is wrapped in literal braces but does not double an internal } like _odbc_value does. The driver value originates from an installed-driver allowlist (_pick_driver) or settings.ini, with no clear HTTP-controlled path, so it was not pursued as a finding; a deeper trace of whether the 驱动 settings key can be influenced via /db/save values dict was not exhausted.
