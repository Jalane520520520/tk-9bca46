# Entity: auth_module (`spm_report/auth.py`)

**Criticality: CRITICAL** — the only authentication/authorization gate for the local web UI.

## Responsibility
Account store (`users.json`), password hashing/verification, roles, trial accounts,
admin bootstrap, and certificate-based admin reset.

## Key behaviours (verified against source)
- **Password hashing**: `_hash` uses `hashlib.pbkdf2_hmac('sha256', ..., salt, 200_000)`.
  Per-user 16-byte random salt (`secrets.token_bytes(16)`). No plaintext stored.
- **Verification**: `verify()` compares with `hmac.compare_digest` (constant-time). Returns
  the role string or `None`. Good: no timing-side-channel in the compare.
- **Account store at rest**: `save()`/`load()` wrap the JSON in `secret.protect`/`unprotect`
  (DPAPI on Windows, XOR on dev). Mirror copies written to `ProgramData`/`LOCALAPPDATA`
  via `_mirrors`. A legacy *unsealed* `users.json` whose top-level has `users` is still
  accepted by `load()` (backward-compat path) — note this fallback trusts an unencrypted file.
- **Roles**: `admin` (manage accounts/password), `operator` (generate reports only).
  Enforced at the HTTP layer (`roles.is_admin`, route `Access.ADMIN`, plus sudo re-auth).
- **Bootstrap**: `setup_admin`/`init_admin` only run when `needs_setup()` is true
  (no users, no `.installed` marker, no mirror). `init_admin` prints a one-time
  `secrets.token_urlsafe(6)` password.
- **Minimum password length 6** (`setup_admin`, `_post_admin` adduser/save). Weak policy
  but enforced consistently.
- **Trial / expiry**: `add_trial`, `trial_left`, `check_access`. `check_access` trusts the
  local system clock (`datetime.datetime.now()`), mitigated only by a `last_seen` watermark
  with a 10-minute `CLOCK_SLACK`. See [CWE-367](../vulnerabilities/CWE-367.md).
- **Admin reset**: `reset_with_certificate(raw, password, ...)` delegates signature/machine
  checks to `license.check_reset`; blocks replay via `data['reset_used']` serial list. The
  `public_key_b64` override is **None** on the production call path (`web_post_login._post_forgot`
  passes only `cert, new`), so the embedded trusted key is used.

## Trust boundaries / inputs
- `name`, `password`, uploaded `cert` bytes all originate from unauthenticated HTTP POSTs
  (`/login`, `/setup`, `/forgot` are `Access.ALWAYS`).
- Account-store files are OS-user-writable; integrity depends on `secret.protect`.

## Associated vulnerability classes
- [CWE-287/CWE-306 Authentication & Access Control](../vulnerabilities/CWE-287.md)
- [CWE-367 Clock/TOCTOU trust (trial)](../vulnerabilities/CWE-367.md)
- [CWE-327 Weak at-rest protection (dev XOR via secret.py)](../vulnerabilities/CWE-327.md)
