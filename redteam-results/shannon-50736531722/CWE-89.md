# CWE-89 — SQL Injection (status: mitigated, with a residual connection-string note)

## Where it lives
`spm_report/sources/sql.py`, `spm_report/sources/sql_queries.py`.

## Current state — mitigated
Request-derived values never enter SQL text. Every query flows through
`_run → _run_locked → cur.execute(sql, params)` where:
- `sql` is always a **named template** fetched from the shipped `queries.sql`
  (`self.queries.get(name)`), never built from request strings.
- Variable inputs (machine numbers, assignment/title, date windows) are passed only as the bound
  `params` tuple — pyodbc parameterisation.
- `check_read_only` (allow-list: must start with `SELECT`/`WITH`, single statement, keyword
  blocklist incl. `EXEC`, `xp_`, `sp_`, `OPENROWSET`) is applied to every template as
  defence-in-depth, after comment/string stripping.

## Residual issue — ODBC connection-string injection (hardening, low severity)
`connection_string()` braces `;{}`/edge spaces only for `UID`/`PWD` (`_odbc_value`). `SERVER=` and
`DATABASE=` are interpolated raw. A server or database name containing `;` could inject extra ODBC
keywords (e.g. toggling `Trusted_Connection`, `TrustServerCertificate`). These values come from
admin-controlled `settings.ini` / enumerated DB names, so exploitation needs admin control — flag
as hardening, not an unauthenticated SQLi.

## What NOT to do (to keep this mitigated)
- Do not add a query path that concatenates request data into the SQL string instead of binding it.
- Do not bypass `check_read_only` for new query templates.
- Do not interpolate server/database names into the ODBC connection string without bracing them
  like `_odbc_value` does for credentials.
