
# SPM Report — Security Knowledge Base Index

Audited scope (configured): `auth.py`, `license.py`, `secret.py`, `sources/sql.py`, plus the
supporting config, state-persistence, and web request-handling modules reached while tracing
end-to-end flows.

## Architecture
- [architecture.md](architecture.md) — trust zones, data flows (login, report generation,
  licensing, admin reset), and availability/criticality notes.

## Entities
- [auth_module](entities/auth_module.md) — **CRITICAL**. Account store, PBKDF2 verification,
  roles, trials, certificate-based admin reset.
- [license_module](entities/license_module.md) — **CRITICAL**. Ed25519 license/reset certificates,
  machine fingerprint, clock-rollback watermark.
- [secret_module](entities/secret_module.md) — **CRITICAL**. At-rest protection: DPAPI (Windows) /
  repeating-key XOR (dev).
- [sql_source](entities/sql_source.md) — **STANDARD**. Read-only Condmaster SQL access,
  parameterised queries, read-only guard.
- [config_module](entities/config_module.md) — **STANDARD**. `settings.ini`/`report.ini`,
  stored SQL password.
- [web_request_handler](entities/web_request_handler.md) — **CRITICAL**. HTTP front door,
  routing, sessions, role/sudo enforcement.
- [state_persistence](entities/state_persistence.md) — **STANDARD**. Atomic writes and
  damaged-file quarantine.

## Vulnerability classes
- [CWE-327](vulnerabilities/CWE-327.md) — Broken crypto: dev-mode repeating-key XOR with adjacent
  key, no MAC (secret.py).
- [CWE-807](vulnerabilities/CWE-807.md) — Anti-rollback HMAC keyed on the user-visible machine code
  (license.py).
- [CWE-367](vulnerabilities/CWE-367.md) — Trial/license enforcement trusts the local clock
  (auth.py, license.py).
- [CWE-287](vulnerabilities/CWE-287.md) — Authentication & access control: controls present;
  residual pre-auth/legacy-store, CSRF-token-absence, weak policy, unenforced localhost binding.
- [CWE-89](vulnerabilities/CWE-89.md) — SQL injection: mitigated by parameterisation + read-only
  guard; residual ODBC connection-string injection via unbraced SERVER/DATABASE.
