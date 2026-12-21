# Entity: sql_source (`spm_report/sources/sql.py`, `sql_queries.py`, `sql_errors.py`)

**Criticality: STANDARD** — read-only external data source feeding reports.

## Responsibility
Connect to Condmaster SQL Server via pyodbc and run a fixed catalogue of read-only queries.

## Key behaviours (verified against source)
- **Parameterised queries**: every data query runs through `_run` → `_run_locked` →
  `cur.execute(sql, params)`. `sql` is always a *named template* from the shipped
  `queries.sql` (`self.queries.get(name)`); request-derived values (machine numbers,
  date windows `(lo, hi)`, assignment/title) are passed only as bound `params` tuples.
  **No request string is concatenated into SQL.** SQL injection via these paths is mitigated.
- **Read-only guard**: `sql_queries.check_read_only` strips comments/strings, forbids multiple
  statements (`;`), requires a leading `SELECT`/`WITH`, and rejects a large keyword blocklist
  (INSERT/UPDATE/DELETE/EXEC/xp_/sp_/OPENROWSET...). Applied to every template, including the
  dynamically trimmed `MR_OLD3` variant and `old_table`. This is a defence-in-depth guard over
  already-trusted templates. Note: `@@VERSION` in `check()` is a hardcoded literal, not user data.
- **Connection string**: `connection_string` braces `;{}`/edge-space in `UID`/`PWD` via
  `_odbc_value`, but **does not brace `SERVER=` or `DATABASE=`**. `server`/`database` derive
  from admin-controlled `settings.ini` and from `list_databases()` output. A malicious or crafted
  server/database name containing `;` could inject extra ODBC keywords — requires admin control,
  so low severity, flagged as hardening. `ApplicationIntent=ReadOnly` and
  `TrustServerCertificate=yes` (Driver 18) are set — the latter disables TLS cert validation
  for the DB connection (operationally expected on LAN, noted).
- **Concurrency**: a single pooled connection per database guarded by an `RLock`; cache with
  TTL. `close()` holds the lock to avoid use-after-close crashes.
- **Error text**: `sql_errors.friendly_error` maps driver errors to Chinese messages; it does not
  echo raw request data, but surfaces server names and driver error codes to the UI.

## Trust boundaries / inputs
- `machine.no`, date ranges, and database name selectors originate from HTTP form fields
  (`web_post_report`, `web_dbchoice`). They reach SQL only as bound parameters.
- Query templates and the SQL credentials are trusted local config.

## Associated vulnerability classes
- [CWE-89 SQL Injection — mitigated by parameterisation + read-only guard](../vulnerabilities/CWE-89.md)
  (with the residual ODBC connection-string injection note).
