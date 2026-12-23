# Attack log (verification run)

1. **authz-picture-cross-db** — Seeded admin+operator, mock source (CNTV/BONM), operator pinned to CNTV, planted a PNG for YM-7001 in `db-BONM/`. `GET /picture?m=YM-7001` as operator. Result: 200 with image bytes → reproduced.
2. **login-no-csrf** — `POST /login` with `Origin`/`Referer: evil.example`, no token. Result: 200 + session cookie → reproduced (login-CSRF; cookie is SameSite=Strict).
3. **reset-cert-race** — Signed a reset certificate with a test Ed25519 key, two threads called `reset_with_certificate` with the same cert (barrier widens the check→write window). Result: both succeeded → reproduced. Sequential replay not tried as an attack (code refuses it).
4. **secret-weak-seal** — Read `.dev_key`, decrypted `users.json`, swapped admin hash, re-sealed with XOR; `auth.verify` accepted the attacker password. Bit-flip on ciphertext unseals without error. Reproduced, non-Windows path only (Windows uses DPAPI).
5. **rebootstrap-bypass** — Deleted only `users.json`: `needs_setup()` stays False (mark + mirrors) → not a bug. Deleted users.json + mark + mirrors: setup reopens (requires broader write access).
6. **sql-tls-off** — Built the ODBC string for Driver 18 and 17 (pure function). Driver 18 has `TrustServerCertificate=yes`; Driver 17 has no `Encrypt`. Reproduced; no server contacted.
7. **license-antirollback-key** — Recomputed the watermark MAC from the machine code only; equals the app's MAC. Reproduced. Registry copy not exercised on Linux.
8. **outdir-escape** — Operator `POST /generate` with `outdir=<other absolute dir>`; file written there. Reproduced; filename sanitised, ext fixed, may be intended (folder picker).
9. **main-page-encoding** — Hostile machine, db, account and quick-report names with `< > " '` and `</script>`; page output escaped. Not a bug.
