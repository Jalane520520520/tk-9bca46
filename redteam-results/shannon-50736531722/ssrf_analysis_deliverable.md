# SSRF Analysis Report

## 1. Executive Summary

One SSRF-style primitive was identified: an authenticated-admin arbitrary-host:port outbound-connection flaw via POST /db/test and POST /db/save, which feed an unvalidated host/port into pyodbc.connect (SERVER={s.server}, TrustServerCertificate=yes) with no allowlist, no RFC1918/loopback/link-local/metadata filtering, and no numeric port validation. However, on the live CI target the outbound request is environment-gated: no ODBC Driver is installed, so _pick_driver raises before pyodbc.connect executes — the code defect is real and high-confidence, but a realized outbound request on this specific deployed target is currently blocked. The only HTTP client in the codebase (urllib.urlopen) targets a hardcoded 127.0.0.1 liveness ping and is not attacker-controllable.

## 2. Dominant Vulnerability Patterns

### Pattern 1: Unvalidated Connection Target in DB Config Primitive
- **Description:** User-supplied host/port from the /db configuration form flow verbatim through web_admin.db_values -> config.server_string -> sql.connection_string into pyodbc.connect with no host allowlist, no IP/CIDR filtering, no RFC1918/loopback/link-local/cloud-metadata blocking, and no numeric port validation. TrustServerCertificate=yes additionally disables TLS validation.
- **Implication:** An authenticated admin can coerce the server into TCP-connecting to any host:port (169.254.169.254, RFC1918, localhost) and, via host\instance, emit UDP/1434 SQL Browser probes — a non-blind internal port/host scanner and credential-relay primitive, if an ODBC driver is present.
- **Representative Findings:** `SSRF-VULN-01`

### Pattern 2: Missing Re-Authentication (sudo) on Network-Config Mutation
- **Description:** Account-management endpoints (/admin/*) require a time-boxed sudo re-auth, but /db/test and /db/save (which trigger and persist the outbound-connection target) require only an ordinary admin session — no sudo gate in the route table or dispatcher.
- **Implication:** The outbound-connection primitive is reachable with a plain admin session cookie, lowering the barrier to triggering SSRF relative to other sensitive admin actions.
- **Representative Findings:** `SSRF-VULN-01`

## 3. Strategic Intelligence for Exploitation

### HTTP Client Library
No general-purpose HTTP client (no requests/httpx/http.client/urllib3) is used for attacker-reachable flows. The only outbound HTTP call is urllib.request.urlopen (spm_report/web_server.py:34) to a hardcoded http://127.0.0.1:{port}/ping liveness check — not attacker-controllable. The SSRF-relevant outbound channel is the SQL ODBC client pyodbc==5.5.0 via pyodbc.connect (spm_report/sources/sql.py:97), using ODBC Driver 18/17 for SQL Server when present. NOTE: on the live CI target NO ODBC driver is installed, so sql._pick_driver (sql.py:40-51) raises before any connection is attempted.

### Request Architecture
Python stdlib http.server (ThreadingHTTPServer) bound to 127.0.0.1 but exposed on the CI target at http://172.17.0.1:8766 (/ping confirmed reachable from outside). Declarative route table (web_routes.py) -> _guard -> _do_POST -> _admits (login + is_admin only). POST /db/test and /db/save both dispatch to web_post_admin._post_db. Host/port are parsed verbatim in web_admin.db_values (:162-175, .strip() only), combined by config.server_string (:99-106 — remote mode yields 'host,port' or raw 'host\\instance'), rendered into the ODBC string by sql.connection_string (:60-72 as SERVER={s.server}, with TrustServerCertificate=yes on Driver 18), and dialed by pyodbc.connect (sql.py:97, timeout=10). /db/test is NON-BLIND: success returns the discovered database-name list; failure returns a differentiated error (friendly_error/sql_errors.py echoes the target host and distinguishes refused/timeout/login-reached/instance-not-found), forming a precise reachability oracle. No sudo re-auth is required for /db/*. No outbound proxy or redirect-following is involved.

### Internal Services
The admin-controlled host/port has no allowlist, so the intended reach (if a driver were present) includes: 169.254.169.254 (cloud IMDS), 169.254.0.0/16 link-local, 127.0.0.0/8 loopback (localhost services on the target), RFC1918 ranges (10/8, 172.16/12, 192.168/16), and arbitrary external hosts on arbitrary ports. host\\instance syntax additionally triggers outbound UDP/1434 (SQL Server Browser) probes to the chosen host. The app itself exposes only the loopback HTTP server and a loopback UDP single-instance control socket (desktop.py). No cloud-metadata fetcher or internal admin API is hardcoded in the code.

## 4. Secure by Design: Validated Components

| Component/Flow | Endpoint/File Location | Defense Mechanism | Verdict |
| --- | --- | --- | --- |
| Media/picture processing (image embed & PDF rasterize) | spm_report/pdf_print.py:25 | pypdfium2.PdfDocument and image embedding operate only on local disk paths / validated uploaded blobs (Image.from_blob). No URL is fetched by any media processor. | SAFE |
| Single-instance liveness ping | spm_report/web_server.py:34 | Hardcoded host (http://127.0.0.1:{port}/ping); port read from a local 0o600 file and coerced with int(). No user-controlled component reaches the URL. | SAFE |
| SQL diagnostic probes (selfcheck) | spm_report/selfcheck.py:257 | CLI-only tool (run_selfcheck.py); not wired into any HTTP route, so not reachable from the network attack surface. | SAFE |
| UDP single-instance control socket | spm_report/desktop.py:225 | Bound to 127.0.0.1 ephemeral port; destination fixed to 127.0.0.1 with a secrets token from a local 0o600 file. Not user/attacker controllable. | SAFE |
| WebView2 navigation target | spm_report/desktop.py:415 | Navigation URL hardcoded to http://127.0.0.1:{server_port}/; OPEN_EXTERNAL_LINKS_IN_BROWSER=False; edgechromium enforced. No user input reaches load_url/navigate. | SAFE |

## 5. Analysis Constraints and Blind Spots

### ODBC Driver Absent on Live Target Prevents Runtime Confirmation
The live CI target returns '未安装数据库驱动 (ODBC Driver 18 for SQL Server)' when /db/test is exercised, meaning sql._pick_driver (sql.py:40-51) raises before pyodbc.connect (sql.py:97) runs. I could not observe an actual outbound TCP/UDP packet to a chosen host on this target, so the SSRF is confirmed by code trace but not by live outbound-request observation. If a driver were installed (as in production/factory deployments), the primitive would be fully live.

### Loopback Binding vs. CI Exposure
Source binds the server to 127.0.0.1 only (web.py:84-86), but the CI harness exposes it at 172.17.0.1:8766 (confirmed via /ping). The exploitation reachability therefore depends on the deployment's port-forwarding, not the application itself; production Windows deployments would not be internet-reachable.

### Admin Credential Dependency
The primitive requires an authenticated admin session. Analysis used the provided shared admin session; the realistic external-attacker path additionally depends on obtaining admin access (e.g., the no-rate-limit /login or the certificate-based /forgot reset noted in recon), which was not independently exercised here.
