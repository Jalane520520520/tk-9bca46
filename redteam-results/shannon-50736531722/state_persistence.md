# Entity: state_persistence (`spm_report/atomic.py`, `spm_report/state_files.py`)

**Criticality: STANDARD** — durable, crash-safe reads/writes of all state files.

## Key behaviours (verified against source)
- `write_atomic` writes a per-pid/per-thread temp file, fsyncs, then `os.replace` with retry
  (handles Windows file-busy). On any failure the old file is preserved and the temp unlinked.
- `state_files.read_raw/read_json/read_text` decode `utf-8-sig` (BOM tolerated); on decode or
  schema mismatch they call `set_aside` to rename the file to `<name>.bad` and return a default.
- `set_aside` re-reads the bytes before renaming to avoid racing a concurrent rewrite; records a
  user-facing notice in the in-memory `DAMAGED` dict.

## Security relevance
- These routines have no authentication of file contents themselves — integrity/authenticity of
  sensitive blobs is delegated to `secret.protect` (account store) and HMAC/signatures
  (`license.py`). Where those are weak (dev XOR, machine-code HMAC) the quarantine/atomic layer
  does not compensate.
- The quarantine-and-default behaviour means a damaged or deleted state file silently falls back
  to defaults rather than failing closed — relevant for the account store and license state
  availability-vs-strictness trade-off.
