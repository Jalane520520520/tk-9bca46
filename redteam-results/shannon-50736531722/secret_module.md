# Entity: secret_module (`spm_report/secret.py`)

**Criticality: CRITICAL** — the at-rest confidentiality/integrity layer for the account store
and the SQL password.

## Responsibility
`protect(text, folder)` / `unprotect(blob, folder)` for sensitive on-disk blobs.

## Key behaviours (verified against source)
- **Windows path**: `_dpapi` calls `CryptProtectData`/`CryptUnprotectData` (DPAPI). Blob prefixed
  `dpapi:`. This is an appropriate OS-backed mechanism (keyed to the Windows user).
- **Non-Windows / dev path**: `protect` returns `dev:` + base64 of a **repeating-key XOR**
  (`b ^ key[i % len(key)]`). The key is `_dev_key(folder)` = 32 random bytes stored in
  `.dev_key` **in the same folder as the protected file**. `unprotect` reverses it.
- Because the XOR key sits next to the ciphertext, the `dev:` scheme provides **no
  confidentiality against anyone who can read the folder** — it is obfuscation, not encryption,
  and the ciphertext is trivially malleable (no MAC/authentication).
- `unprotect` raises on unknown prefixes; `_dpapi` raises `OSError` when the blob came from
  another machine/user (correct cross-machine failure).

## What this protects
- `users.json` (role grants + PBKDF2 hashes/salts) via `auth.save`/`auth.load`.
- `settings.ini` `密码密文` (SQL Server password) via `config.save_db_settings`/`load_settings`.

## Associated vulnerability classes
- [CWE-327 Use of a broken/risky cryptographic algorithm](../vulnerabilities/CWE-327.md)
  (repeating-key XOR with adjacent key; no integrity/authentication on sealed blobs).
