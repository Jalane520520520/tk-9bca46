# Entity: config_module (`spm_report/config.py`)

**Criticality: STANDARD** — resolves install root and loads/saves `settings.ini` / `report.ini`.

## Key behaviours (verified against source)
- `ROOT` = executable dir when frozen, else package parent. All state files are resolved
  relative to `ROOT`.
- `Settings` carries the SQL `server/auth/user/password/driver/databases` and `output_dir`.
- **SQL password at rest**: `save_db_settings` stores `密码密文 = secret.protect(password, folder)`
  and blanks the legacy plaintext `密码` field. `load_settings` prefers `密码密文` →
  `secret.unprotect`; on failure it falls back to empty (fails safe). If only legacy plaintext
  `密码` is present it is read as-is (backward-compat path reads an unencrypted secret).
- `_read` routes through `state_files` so a corrupt ini is quarantined (`.bad`) and defaults used.
- `documents_dir()` reads the user's shell-folder registry value; `output_dir` may be set from
  config and is joined under `ROOT` when relative.

## Associated vulnerability classes
- [CWE-327](../vulnerabilities/CWE-327.md) (inherits the dev-XOR weakness for the stored SQL password)
