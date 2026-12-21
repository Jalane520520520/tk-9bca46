# Injection False Positives / Safe Entries

## INJ-04 — Data-plane query sink (sources/sql.py:162 `_run_locked` -> cur.execute)
- **Queue verdict:** `safe`, `externally_exploitable: false` (documented for completeness only).
- **Why safe:** All data-plane queries use static named query text loaded from `queries.sql` with `?` placeholders; user values are passed as a bound `params` tuple to `cur.execute(sql, params)` (sql.py:162). No user input is concatenated into SQL text. The only dynamic SQL edit strips `MR_OLD3` lines (sql.py:122-124), which removes text and cannot inject. `check_read_only()` allowlist is additionally enforced before every execute (sql.py:121,135).
- **Live:** Not reachable to a real SQL Server on the CI target anyway — the active data source is a `MockSource` (SPM_TEST_DATABASE=local). No injection signal possible.
- **Conclusion:** Correct parameterized defense for the SQL-val slot. Not a vulnerability — recorded here, not emitted via add_exploit.
