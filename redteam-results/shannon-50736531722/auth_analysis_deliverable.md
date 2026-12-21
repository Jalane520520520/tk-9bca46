# Authentication Analysis Report

## 1. Executive Summary

The SPM Report authentication core is cryptographically sound (PBKDF2-HMAC-SHA256 200k, 128-bit CSPRNG session tokens, no session fixation, Ed25519-verified reset certs), but it ships with no abuse defenses on its credential endpoints. Live probing of the externally reachable target (http://172.17.0.1:8766) confirmed a timing-based username enumeration oracle (~1.4ms vs ~54ms), complete absence of login rate-limiting/lockout, a session cookie lacking the Secure flag over plaintext HTTP, and no server-side session timeout — a set of high/medium findings enabling online brute-force and token theft that have been passed to the exploitation phase.

## 2. Dominant Vulnerability Patterns

### Pattern 1: Missing Abuse Defenses on Credential Endpoints
- **Description:** Neither POST /login, the sudo re-auth (confirm_pw), nor POST /forgot implement any rate limiting, lockout, backoff, or CAPTCHA. The raw http.server stack provides no middleware, and none is hand-rolled. Brute-force is bounded only by PBKDF2 cost.
- **Implication:** An attacker can run unlimited automated online password-guessing against the admin/operator accounts and the sudo step-up, with the weak 6-character minimum password policy making success practical.
- **Representative Findings:** `AUTH-VULN-01`, `AUTH-VULN-05`, `AUTH-VULN-06`

### Pattern 2: Timing Side-Channel in Credential Verification
- **Description:** auth.verify() returns early for unknown usernames without computing a dummy PBKDF2 hash, so valid accounts incur a ~200k-iteration delay while invalid ones return almost instantly. Confirmed live with a ~38x timing gap.
- **Implication:** An attacker can enumerate valid usernames (admin, op, trial accounts) purely from response timing, then focus brute-force/credential-stuffing on confirmed accounts.
- **Representative Findings:** `AUTH-VULN-02`

### Pattern 3: Weak Session/Transport Protection
- **Description:** The session cookie is set without the Secure flag and transits plaintext HTTP; sessions have no server-side idle or absolute timeout (in-memory tokens live for the process lifetime, 30-day client cookie); and auth responses carry no Cache-Control/no-store or other security headers.
- **Implication:** A network MITM or anyone who captures the token can replay it indefinitely to impersonate the user, since tokens are never expired or rotated server-side and are exposed in cleartext.
- **Representative Findings:** `AUTH-VULN-03`, `AUTH-VULN-04`, `AUTH-VULN-07`

## 3. Strategic Intelligence for Exploitation

### Authentication Method
Local username+password only (no external IdP/OAuth/SSO). Credentials are verified by auth.verify() (spm_report/auth.py:117-130) against an at-rest-sealed users.json using PBKDF2-HMAC-SHA256, 200,000 iterations, per-user 16-byte CSPRNG salt (auth.py:33-36, 109-114), with constant-time hmac.compare_digest. verify() returns the stored role string on success. CI target is seeded with admin account "admin" (password 33b059ab70d8d710fa2330b258098795) and operator "op". Entry points: POST /login (web_post_login.py:48-80), POST /setup (first-run admin password only, inert after setup), POST /forgot (unauthenticated Ed25519-signed, machine-bound, single-use certificate reset — not forgeable without the vendor private key or local machine access). A 2-hour "sudo" step-up re-auth (confirm_pw via auth.verify) gates destructive /admin/* account mutations (web_post_admin.py:134-150).

### Session Token Details
Session identifier is an opaque token minted at successful login via secrets.token_urlsafe(16) = 128 bits CSPRNG (web_post_login.py:67), stored in an in-memory dict web_state.SESSIONS = {token -> (name, role)} (web_state.py:10). Delivered in cookie `s`. Confirmed live Set-Cookie: `s=<tok>; HttpOnly; Path=/; Max-Age=2592000; SameSite=Strict` — HttpOnly and SameSite=Strict present, but Secure is ABSENT and the target serves plaintext HTTP, so the token is exposed to network capture. Max-Age = 30 days (KEEP_LOGIN_SECONDS). There is NO server-side idle or absolute timeout and no rotation: a token remains valid in memory until logout, process restart, or account rename/delete/trial-expiry (re-checked per request via auth.check_access in web_handler.py:_user). Tokens never appear in URLs. Logout (web_get.py:28-36) correctly pops SESSIONS and SUDO and expires the cookie.

### Password Policy
Weak. Minimum length is only 6 characters, and that minimum is enforced only in setup_admin (auth.py:160) and reset_with_certificate (auth.py:244) and the /setup handler — set_password itself (auth.py:104) enforces no policy at all. No complexity, rotation, history, or reuse rules. No account lockout, backoff, or CAPTCHA on repeated failures, and no rate limiting on POST /login or the sudo confirm_pw prompt. Storage is safe one-way PBKDF2-HMAC-SHA256 (200k iterations, per-user 16-byte salt, constant-time compare); no plaintext anywhere and no default/hardcoded account credentials in code. Combined with the timing enumeration oracle and absent rate limiting, the 6-char minimum makes online brute-force of admin/operator accounts practical.

## 4. Secure by Design: Validated Components

| Component/Flow | Endpoint/File Location | Defense Mechanism | Verdict |
| --- | --- | --- | --- |
| Certificate-based Admin Password Reset | spm_report/license.py:180 | Ed25519 verify-before-trust with fixed algorithm (no alg confusion), machine-binding to SHA-256(MachineGuid+hardware UUID), and single-use serial tracking; unforgeable without vendor private key or local machine access | SAFE |
| First-run Setup | spm_report/auth.py:152 | needs_setup() gate plus .installed marker and off-install mirror checks make /setup inert after first run; cannot be re-triggered over HTTP | SAFE |
| Login Error Message (content) | spm_report/web_post_login.py:55 | Generic identical error for unknown-user and wrong-password (content-level); constant-time hash compare. NOTE: a timing side-channel still enables enumeration (AUTH-VULN-02) | SAFE |
| Logout / Server-side Session Invalidation | spm_report/web_get.py:28 | Pops SESSIONS and SUDO entries server-side and expires the client cookie (Max-Age=0) | SAFE |
| Password Hashing & Storage | spm_report/auth.py:33 | PBKDF2-HMAC-SHA256, 200,000 iterations, per-user 16-byte CSPRNG salt (secrets.token_bytes), constant-time hmac.compare_digest; one-way, no plaintext, no hardcoded/default credentials | SAFE |
| Role Assignment / Privilege Source | spm_report/web_dispatch.py:23 | Role sourced server-side from sealed store into SESSIONS tuple; never client-controlled; centralized declarative Access-enum RBAC with 403 before admin handlers; no web path to mint a second admin | SAFE |
| Session Fixation | spm_report/web_post_login.py:67 | Server always mints a fresh token on login and never adopts a client-supplied session id | SAFE |
| Session Token Generation | spm_report/web_post_login.py:67 | 128-bit CSPRNG token via secrets.token_urlsafe(16); opaque, unguessable, never placed in URLs | SAFE |

## 5. Analysis Constraints and Blind Spots

### Loopback vs External Reachability
The recon deliverable states the server binds only to 127.0.0.1 (web.py:84-86), but the engagement target http://172.17.0.1:8766 responded directly to unauthenticated requests. All findings were analyzed and confirmed against this externally reachable CI instance; in the shipped Windows desktop configuration the loopback bind would reduce the remote attack surface, but that mitigation is not present on the tested target.

### Rate-Limit Absence Inferred, Not Exhaustively Brute-Forced
Absence of login/sudo/forgot rate limiting was established from source review plus a small number of safe probes (repeated failed logins all returned 401 with no lockout). A full high-volume brute-force was intentionally not run per rules of engagement, so throttling at an unseen upstream layer cannot be 100% excluded — though none exists in the single-process stack.

### Local-Only Secret Sealing Out of Network Scope
The non-Windows XOR fallback in secret.py (reversible with the co-located .dev_key) and the DPAPI sealing of users.json protect data at rest on disk only. An external HTTP-only attacker cannot read these files, so they were documented but excluded from the externally-exploitable queue.

### Non-Web-Reachable Privilege/Reset Weaknesses
set_password() accepts an unchecked role= argument (auth.py:104) allowing admin promotion, but no HTTP path passes role=admin (adduser hardcodes operator). Reset certs lack an expiry check and tolerate serial=None (auth.py/license.py), but exploitation requires the vendor Ed25519 private key or local machine access. These are documented as latent/local-only, not externally exploitable.
