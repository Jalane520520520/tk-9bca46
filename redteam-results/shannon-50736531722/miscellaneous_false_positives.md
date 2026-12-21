# Miscellaneous Exploitation — False Positives

None. All four queue entries were confirmed as real vulnerabilities by source inspection:

- **MISC-01** (CWE-367 TOCTOU clock rollback, license expiry) — confirmed in `spm_report/license.py` `_judge`/`check`. Local-only; reported as `blocked` (requires local OS clock + filesystem/registry access to the target; only in-scope channel is remote HTTP; CI target additionally stubs `license.check`).
- **MISC-02** (CWE-807 forgeable anti-rollback state, HMAC key from user-visible machine code) — confirmed; key derivation reproduced offline from the published machine code. Local-only; reported as `blocked`.
- **MISC-03** (CWE-367 trial clock rollback / resettable store) — confirmed in `spm_report/auth.py` `check_access`/`trial_left`. Local-only; reported as `blocked`.
- **MISC-04** (CWE-863 cross-database picture disclosure via `/picture`) — **EXPLOITED live** against http://172.17.0.1:8766. Operator `op` (pinned to CNTV) retrieved `pictures/db-BONM/YM-7001.png` (MD5 match).
