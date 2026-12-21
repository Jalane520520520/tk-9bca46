# Entity: web_request_handler (`web.py`, `web_handler.py`, `web_dispatch.py`, `web_routes.py`, `web_post_*.py`)

**Criticality: CRITICAL** — the HTTP front door and authorization enforcement point.

## Key behaviours (verified against source)
- **Routing/authz**: `web_routes` is the single table of `(handler, Access)`. `RouteMixin`
  enforces: `Access.ALWAYS` → no checks; otherwise `needs_setup()` short-circuits to the setup
  page; `Access.USER` requires a session; `Access.ADMIN` requires `is_admin(user)` else 403.
  Admin POST prefixes (`/admin/`) additionally require sudo re-auth in `_post_admin`.
- **Operator confinement**: for non-admins, `_do_POST` rewrites the form via
  `operator_form` — dropping admin-only fields (title/decimals/thresholds) and pinning the
  database. Good: operators cannot set admin-controlled report fields or arbitrary DB.
- **Sessions**: `_user()` reads the `s` cookie, looks up `web_state.SESSIONS`, and *revokes* the
  session if `auth.check_access` now denies (trial expired). Token is 128-bit urlsafe. Cookie set
  `HttpOnly; Path=/; SameSite=Strict` — no `Secure` flag (loopback HTTP, acceptable). SameSite=Strict
  is the primary CSRF defence; there is no per-form CSRF token.
- **Sudo**: `_sudo()` checks `web_state.SUDO[tok] > now`; account mutations require a fresh
  password confirmation (`confirm_pw` → `auth.verify`) that grants a 2 h window.
- **Multipart/body parsing**: `_form()` parses urlencoded and multipart (file uploads kept in
  `self.files`). No size cap at parse time except per-feature checks (e.g. picture upload caps
  15 MB *after* reading the body — a large upload is still fully buffered).
- **File read-back**: `_post_open` uses `os.path.basename(...)` and an allow-list of `.docx/.pdf`
  plus `made_file(name, user)` — path traversal on the open path is constrained.
- **Error handling**: `_fault` logs to `desktop.log` and returns a generic message; it `html.escape`s
  the fixed fault text. Exceptions do not leak stack traces to the client.
- **Forgot-password / setup / login are `Access.ALWAYS`** (pre-auth). Their safety depends on
  `auth`/`license` (certificate signature for reset, `needs_setup()` for setup).

## Trust boundaries / inputs
- Everything in the request (path, query, cookies, form fields, uploaded files) is untrusted.
- The handler does not itself restrict client source address — localhost-only is a deployment
  assumption not enforced in this scope.

## Associated vulnerability classes
- [CWE-287/CWE-306 Authentication & Access Control](../vulnerabilities/CWE-287.md)
- [CWE-352 CSRF context (SameSite-only defence)](../vulnerabilities/CWE-287.md)
