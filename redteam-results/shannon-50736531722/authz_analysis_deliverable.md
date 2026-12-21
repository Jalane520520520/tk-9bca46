# Authorization Analysis Report

## 1. Executive Summary

The SPM application's authorization model is overwhelmingly robust: RBAC is centralized and dominant (a single route lookup selects both handler and Access level, and the gate runs before every side effect), object ownership is correctly enforced on file endpoints, admin account mutations are sudo-gated, and the unauthenticated /forgot and /setup state-changing endpoints are cryptographically and state-locked. One genuine authorization flaw was identified: a horizontal confinement bypass in GET /picture where an operator's pinned database is used only as a search hint, letting operators read measurement-point pictures from databases outside their assigned scope. All other 12 candidates were verified SAFE.

## 2. Dominant Vulnerability Patterns

### Pattern 1: Database Confinement Treated as a Hint, Not a Filter
- **Description:** In GET /picture the operator's database is correctly pinned to operator_db().name, but the downstream resolver machine_db() uses that value only as the first entry to search and then falls through every other configured database until it finds the requested machine number (web_dbchoice.py:72-80, picture_of at :89-91).
- **Implication:** An operator supplying a machine number (?m=) that does not exist in their assigned database silently receives the picture from whichever other database contains it, defeating the intended per-operator database confinement for the picture endpoint.
- **Representative Findings:** `AUTHZ-VULN-01`

### Pattern 2: Denylist-Based Field Stripping (Defense-in-Depth Fragility)
- **Description:** operator_form (web_routes.py:77-88) strips admin-only fields via a denylist (title, decimals, th_all, th_for, th|*) rather than an allowlist. It is currently safe because the strip list exactly matches every consumer key string with no case/normalization divergence, but any future admin field added to a USER handler would silently reach operators.
- **Implication:** No current exploit, but a latent escalation surface: the pattern fails open by default, so a future field addition could leak admin report-configuration capability to operators without any explicit error.
- **Representative Findings:** `AUTHZ-VULN-01`

## 3. Strategic Intelligence for Exploitation

### Session Management Architecture
Session identity comes from an opaque random cookie 's' (secrets.token_urlsafe(16)) mapping to an in-memory web_state.SESSIONS dict {token -> (name, role)}. Role is never client-controlled and is re-validated against the sealed users.json on every request via auth.check_access (web_handler.py:57-62), evicting revoked sessions immediately. The authenticated username (user[0]) is used directly for object-ownership checks (made_file owner equality) and the role (user[1]) for is_admin. Cookie is HttpOnly + SameSite=Strict (primary CSRF defense; no anti-CSRF tokens exist), Secure absent (acceptable over loopback). No idle/absolute server-side timeout; client-bound 30 days. Downstream guards correctly trust the server-side tuple, not any client-supplied identity.

### Role/Permission Model
Strictly linear two-role model plus anon: anon(0) -> operator(5) -> admin(10). Exactly one admin per install; no web/API path mints a second admin or promotes an operator (/admin/adduser hard-codes role='operator' at web_post_admin.py:217; /admin/save never passes a role arg so role is immutable; trial branch forces operator). RBAC is enforced centrally in web_dispatch.py: _admits/_admits_get check the route's Access enum (ALWAYS/SIGNED_OUT/USER/ADMIN from web_routes.py) BEFORE dispatching the handler. Access.ADMIN routes call is_admin(user) (roles.py:9-11) and return 403 for operators. Route match and gate are inseparable (same post_route() result selects both handler and Access level), so no path-variation (trailing slash, case, %2e, double slash, query) can route to an admin handler while escaping the ADMIN gate — variations fail closed to 404. A 2h step-up 'sudo' (re-enter current admin password) additionally gates destructive /admin/* account mutations but NOT /db/* or /pictures/upload.

### Resource Access Patterns
Single-tenant: no tenant/org boundary exists. Report files (/download, /open) use an in-memory ownership registry web_state.STATE['made'] keyed by link name but storing Made(path, owner); made_file (web_report.py:124-139) enforces owner==user[0] plus basename normalization and .docx/.pdf suffix before any read/open — IDOR-safe including on ~N collision suffixes. Quick-report cards (quick_reports.json) and in-db machine pictures are a single global store shared by all operators by design (no owner to violate) — index bounds are checked (i.isdigit() + >= len). The DATABASE axis is the only confinement for operators: operator_db() pins the db on report routes (/devices,/generate,/preview,/print,/quick/print) reliably, and these apply a hard machine filter against the pinned db. The exception is GET /picture, where the pinned db is only a search hint and machine_db() falls through all configured databases (the one confirmed flaw). Admin-supplied db/host flow raw into ODBC SERVER=/DATABASE= (sql.py:60-73, unbraced) — admin-only SSRF/ODBC-injection surface, outside the vertical-escalation boundary but noted for the SSRF/injection track.

### Workflow Implementation
Two multi-step workflows exist and both enforce prior state correctly. (1) Sudo step-up: /admin/* mutations check _sudo() (web_handler.py:64-68) — a server-side, token-keyed, non-forgeable expiry datetime in web_state.SUDO — BEFORE any account mutation in all three branches (save/adduser/delete); within the 2h window subsequent mutations proceed without re-prompt (intended). (2) DB test-then-save handshake: /db/save refuses with 409 unless DB_TESTED[token] exists AND exactly matches the submitted values across every key (web_post_admin.py:117-128), keyed per session token so cannot be satisfied by another admin or bypassed by test-A-save-B. Note the asymmetry: /db/test, /db/save and /pictures/upload are admin-only but NOT sudo-gated, so an admin with a hijacked session (not password) could repoint the DB (persisted SSRF) or replace figures without re-auth — a design weakness rather than a privilege-boundary bypass since admins are authorized for these actions. The unauthenticated /forgot (cert-based admin reset) and /setup (first-run) are both self-locking: /forgot requires a vendor Ed25519-signed, machine-bound, reset_admin cert with single-use serial (serial=None replay correctly blocked via None in [None]); /setup is disabled once users+.installed+mirrors exist and is re-checked inside setup_admin.

## 4. Vectors Analyzed and Confirmed Secure

| Endpoint | Guard Location | Defense Mechanism | Verdict |
| --- | --- | --- | --- |
| GET /admin, GET /db, GET /pictures | spm_report/web_dispatch.py:34-42 | Access.ADMIN gate runs in dispatch before handler invocation; handlers do no pre-gate work; operators receive 403 denied page | SAFE |
| GET /download | spm_report/web_report.py:124-139 (made_file), web_get.py:43 | Per-user object ownership registry (entry.owner == user[0]) + os.path.basename traversal block + .docx/.pdf suffix allowlist, enforced before file read | SAFE |
| POST /admin/* (sudo workflow) | spm_report/web_handler.py:64-68, web_state.py:9-11 | Sudo window is a server-side token-keyed expiry datetime, non-forgeable by client; cleared on logout; checked before every account mutation | SAFE |
| POST /admin/save, /admin/adduser, /admin/delete | spm_report/web_post_admin.py:120-167 | Access.ADMIN gate (403 for operators) + sudo re-auth check (web_handler.py:64-68) dominating all three mutation branches; role hard-coded to operator, never promotable; self-delete/self-rename blocked | SAFE |
| POST /db/test, POST /db/save | spm_report/web_post_admin.py:75-135 | Access.ADMIN gate + per-token DB_TESTED test-then-save handshake with exact value match (409 otherwise); authorization boundary intact (SSRF capability is admin-authorized by design) | SAFE |
| POST /devices, /estimate, /preview, /generate, /print | spm_report/web_routes.py:77-88 (operator_form), web_dispatch.py:66-67 | operator_form strips admin-only fields (title/decimals/th_all/th_for/th\|*) and unconditionally pins db=operator_db() on every non-admin POST; strip list exactly matches consumer keys with no case/normalization divergence | SAFE |
| POST /forgot | spm_report/auth.py:248-274, license.py:538-557 | Vendor Ed25519 signature verification + machine-code binding + reset_admin flag + single-use serial (reset_used); fail-closed, no dev/env bypass; serial=None replay correctly blocked (None in [None] is True) | SAFE |
| POST /open | spm_report/web_report.py:124-139 (made_file), web_post_report.py:269 | Same made_file ownership guard (owner==user[0]) enforced before open_file side effect; ~N collision suffixes assigned to new writer, never bypass existing owner | SAFE |
| POST /pictures/upload | spm_report/web_routes.py:55-57, web_dispatch.py:39-41 | Access.ADMIN gate (403 for operators); ext allowlist + image magic-byte decode + 15MB cap + _safe filename encoding | SAFE |
| POST /quick/print | spm_report/web_post_report.py:162-170 | Index validated with i.isdigit() and int(i) >= len(cards) bounds check; db forced to operator_db() with hard machine filter; single-tenant shared store (no owner to violate) | SAFE |
| POST /setup | spm_report/auth.py:157-174, web_post_login.py:20-31 | needs_setup() requires simultaneous absence of users + .installed mark + all mirror files; re-checked inside setup_admin (TOCTOU-safe); no unauthenticated action can reset the markers | SAFE |
| POST unknown paths | spm_report/web_routes.py:38,66-72, web_dispatch.py:71-72 | Unmatched POST resolves to NOT_FOUND (Access.USER) 404 stub with no side effects; fail-closed (401 for unauthenticated) | SAFE |

## 5. Analysis Constraints and Blind Spots

### Single-Database CI Target Limits Picture Fall-Through Demonstration
The confirmed GET /picture confinement bypass (AUTHZ-VULN-01) requires at least two configured SQL databases where a machine number is absent from the operator's assigned db but present in another. The CI target runs on SPM_TEST_DATABASE=local mock data which may expose only a single database, so the cross-db fall-through may not be live-reproducible on this instance even though the code path is unambiguous. Exploitation feasibility depends on the runtime database inventory.

### Operator Credentials Not Exercised Live
The shared authenticated session is the admin account. The horizontal finding is scoped to the operator role; it was verified by source trace rather than by live operator-session reproduction because operator (op) credentials were not provided. The exploitation phase should authenticate as an operator to confirm.

### Admin-Only SSRF / ODBC-Injection Out of Authz Boundary
GET /picture?db= (admin branch) and /db/* persist unvalidated host/port/db into ODBC SERVER=/DATABASE= (sql.py:60-73, unbraced interpolation). These are genuine capabilities but are admin-authorized by design and do not cross a privilege boundary, so they are excluded from the authz queue and deferred to the SSRF/injection analysis track. The missing sudo re-auth on /db/* and /pictures/upload is a defense-in-depth gap relevant only under session-hijack, not a standalone authz bypass given SameSite=Strict cookies.

### At-Rest Seal Weakness Not Network-Reachable
On the non-Windows CI box, users.json is sealed with repeating-key XOR against a co-located .dev_key (secret.py:62-73), trivially reversible by a local file reader. This is out of the external-attacker HTTP scope and therefore not queued, but noted as a hardening item.
