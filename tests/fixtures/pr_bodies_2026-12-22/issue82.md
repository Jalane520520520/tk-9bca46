**What to build:** The SQL login saved in `settings.ini` cannot be turned back into plain text by any program running as the same Windows user without a key it does not have. Same answer as ticket 75; build them together.

**Source:** red team, ticket 60, run 50636669643 (finding "Saved SQL password recoverable with no key", medium-high). `config.py:129-133` with `secret.py:62-80`: `unprotect(密码密文)` returns the password.

**Needs Jalane first:** same question as ticket 75 (same Windows user or not).

**Blocked by:** 75.

**Status:** ready-for-agent — 2026-12-22 客户: 「每个电脑应该是不同账户，每个现场应该是不一样的」 (one Windows account per PC, sites differ). Read as: the people at one PC share its account, so build the lock; no site can be assumed safe.

- [ ] `redteam-results/claude-50636669643/tests/test_db_password_recoverable.py` moved into `tests/` and passing.

---

Synced 2026-12-22 from Galaxy `.scratch/spm-delivery/issues/76-db-password-at-rest.md`. This issue is the live copy.

