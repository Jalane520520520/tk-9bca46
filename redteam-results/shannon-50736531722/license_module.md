# Entity: license_module (`spm_report/license.py`)

**Criticality: CRITICAL** — gates whether the product may run and backs the admin-reset flow.

## Responsibility
Machine fingerprinting, Ed25519 verification of install/reset certificates, expiry
enforcement with an anti-clock-rollback watermark, and the import/notify GUI.

## Key behaviours (verified against source)
- **Signature check**: `_verify` loads the embedded `PUBLIC_KEY_B64` (or a caller-supplied
  key) as `Ed25519PublicKey` and verifies `sig_b64` over `payload_bytes(data)` — a canonical
  `sort_keys`, separator-fixed JSON of a fixed field set. Strong primitive, used correctly.
- **Machine binding**: `_judge`/`check_reset` require `data['machine'] == machine_code()`.
- **Machine code**: `machine_code()` = `_fmt(sha256('SPM-v1|' + raw))` where `raw` combines
  MachineGuid + hardware UUID (Windows), IOPlatformUUID (mac), `/etc/machine-id` (Linux).
  **This value is displayed to the user** (written to `机器码.txt`, shown in the popup).
- **Expiry + anti-rollback**: `_read_state`/`_write_state` persist the latest date seen,
  authenticated by `_mac(machine, last_seen)` = HMAC-SHA256 with key `sha256('spmstate|'+machine)`.
  **The HMAC key is derived solely from the machine code, which is public to the user.**
  See [CWE-807](../vulnerabilities/CWE-807.md).
- **`machine_id.json`**: `_id_mac` keys HMAC on the *MachineGuid* (not displayed), and only
  accepts a remembered hardware UUID if the MAC matches — this one is sound (copies/edits rejected).
- **Certificate payload validation**: `_judge` validates `serial` type, strict `YYYY-MM-DD`
  expiry format; rejects malformed with `M_BAD`.
- **Reset certificate**: `check_reset` requires a valid signature, machine match, and
  `reset_admin: true`. `import_license` refuses to install a `reset_admin` cert as a normal license.
- **`subprocess.run(['powershell'...])` / `['ioreg'...]`**: fixed argument lists, no shell, no
  attacker-controlled arguments — not a command-injection sink.

## Trust boundaries / inputs
- `license.lic` / reset cert bytes are attacker-supplied files (chosen via file dialog or
  `POST /forgot`). Integrity rests entirely on the Ed25519 signature + machine binding.
- `license_state.json`, registry `HKCU\Software\SPMReport\state` are OS-user-writable; their
  only integrity control is the machine-code-keyed HMAC (weak — see CWE-807).

## Associated vulnerability classes
- [CWE-807 Reliance on a user-visible value for integrity](../vulnerabilities/CWE-807.md)
- [CWE-367 Clock rollback / TOCTOU](../vulnerabilities/CWE-367.md)
- [CWE-287 Authentication (reset flow)](../vulnerabilities/CWE-287.md)
