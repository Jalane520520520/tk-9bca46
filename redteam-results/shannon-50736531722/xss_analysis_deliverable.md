# Cross-Site Scripting (XSS) Analysis Report

## 1. Executive Summary

No exploitable XSS vulnerabilities were identified. All eight documented output sinks (HTML body, HTML attribute, JavaScript, and URL/CSS contexts) apply context-appropriate output encoding — near-universal html.escape() on f-string interpolations, urllib.parse.quote() on URL/CSS contexts, json.dumps()+'</'→'<\/' on the inline-script JSON sink, and breakout-safe client-side escaping in fillOptions(). Live reflected-vector testing (login username echo, unknown-path reflection, admin edit, download/picture error pages) confirmed zero reflections. The exploitation queue is empty.

## 2. Dominant Vulnerability Patterns

### Pattern 1: Disciplined Manual Output Encoding (No Template Engine)
- **Description:** The app emits all HTML via Python f-strings with no template engine, but applies html.escape() at virtually every data interpolation point and urllib.parse.quote() on every URL/CSS-url context. Even DB-derived machine names/numbers and user-supplied titles/filenames are escaped before reaching HTML body and attribute sinks.
- **Implication:** There is no primitive for an attacker to inject un-encoded markup into the DOM through any of the documented sinks, so classic reflected/stored/DOM XSS execution could not be achieved.
- **Representative Findings:** `XSS-VULN-01`, `XSS-VULN-02`, `XSS-VULN-03`, `XSS-VULN-05`

### Pattern 2: Context-Correct JS/JSON and URL Encoding on Dynamic Sinks
- **Description:** The inline-script CARDS sink serializes user-controlled quick.json via json.dumps() (escaping " \) and rewrites every '</' to '<\/', defeating </script> breakout; client-side fillOptions() escapes the double-quote breakout char in attribute context and &/< in text context; img src and CSS url() use urllib.parse.quote() which percent-encodes ' " ( ) < >.
- **Implication:** The dynamic JavaScript, JSON, and URL sinks that would normally be high-value XSS targets are correctly neutralized for their specific render context, leaving no string-breakout or tag-injection opportunity.
- **Representative Findings:** `XSS-VULN-04`, `XSS-VULN-06`, `XSS-VULN-07`

## 3. Strategic Intelligence for Exploitation

### Content Security Policy (CSP) Analysis
Not applicable in the protective sense — NO Content-Security-Policy header is served on any response (confirmed live: responses carry only Server, Date, Content-Type; no CSP, X-Frame-Options, X-Content-Type-Options, or Referrer-Policy). The app renders pervasive inline <script>/<style> blocks and vendored inline JS (IMask, Sortable), which is fundamentally incompatible with a strict CSP, so none was adopted. This means that IF any output-encoding gap were introduced in the future, there would be zero CSP defense-in-depth to blunt it — a single missed html.escape() would become directly executable in the WebView2 (Edge Chromium) DOM. For the current exploitation phase there is no injectable sink to leverage this against.

### Cookie Security
Session cookie `s` is set with HttpOnly and SameSite=Strict (web_post_login.py:73); the Secure flag is absent (acceptable because transport is plain HTTP, and here the CI target is exposed over HTTP on 172.17.0.1:8766). HttpOnly means document.cookie cannot read the token, so even a hypothetical XSS could not directly exfiltrate the session cookie via JavaScript; token theft would require an in-DOM action-on-behalf approach rather than cookie reading. No tokens are stored in localStorage/sessionStorage — the opaque token lives only in the HttpOnly cookie and server-side in-memory SESSIONS dict. SameSite=Strict is the sole CSRF defense (no anti-CSRF tokens exist).

## 4. Vectors Analyzed and Confirmed Secure

| Source | Endpoint/File Location | Defense Mechanism | Render Context | Verdict |
| --- | --- | --- | --- | --- |
| CARDS inline script (quick.json) | spm_report/web_main_page.py:175 | json.dumps(ensure_ascii=False).replace('</','<\/') neutralizes </script> breakout; " and \ escaped by json.dumps prevent string-literal breakout; client renders c.name via textContent and c.color via int()%NCOL | JAVASCRIPT_STRING | SAFE |
| device/item lists (d.devices/d.items) | spm_report/web_main_script.py:121 | html.escape() on machine no/name/group and item labels/techniques/reasons in web_dbchoice.py:175-249; thumbnail URL via urllib.parse.quote() | HTML_BODY | SAFE |
| login/forgot/setup error and status messages | spm_report/web_login.py:40 | html.escape() on error/ok/why/_machine() values; fault page shows a fixed FAULT string, never user input | HTML_BODY | SAFE |
| outdir / title / db / thresholds / username (report form) | spm_report/web_main_page.py:83 | html.escape() applied to every value=/name=/hidden attribute interpolation (outdir:83, title:114, thresholds:86-90, hidden db/selection_db:95-120, name:109) | HTML_ATTRIBUTE | SAFE |
| picture CSS background-image url (m, db) | spm_report/web_dbchoice.py:180 | urllib.parse.quote() percent-encodes quotes and parens — cannot break out of url() or the double-quoted style attribute; same-origin endpoint only | CSS_VALUE | SAFE |
| picture img src (m, db) | spm_report/web_preview.py:75 | urllib.parse.quote() percent-encodes ' " ( ) < > — cannot break out of single-quoted src attribute; same-origin /picture endpoint only | URL_PARAM | SAFE |
| preview HTML (d.html) | spm_report/web_main_script.py:59 | html.escape() on every data cell in web_preview.py _at():46, problem:110, title:152, limit:166, picture note:70; WARN→WARN_HTML replace inserts a fixed constant span only | HTML_BODY | SAFE |
| threshold option list (fillOptions) | spm_report/web_quick_js.py:171 | Client-side escaping: double-quote (the only breakout char) escaped in attribute context, & and < escaped in text context — no tag/attribute breakout possible | HTML_ATTRIBUTE | SAFE |
| title (page <title>) | spm_report/web_login.py:33 | No tainted caller — every caller of page() passes a compile-time constant title; latent unescaped interpolation is unreachable | HTML_BODY | SAFE |
| username / edit / delete / DB form fields (admin pages) | spm_report/web_admin.py:30 | esc=html.escape() applied to topbar username, account rows, edit/delete dialogs, DB form values; manage link via urllib.parse.quote() | HTML_ATTRIBUTE | SAFE |

## 5. Analysis Constraints and Blind Spots

### Vendored Inline JS Libraries Not Line-by-Line Audited
Large third-party JS (IMask, Sortable) is vendored inline as Python string constants (imask_js*.py, sortable_js*.py). These were treated as trusted static constants and not audited for script gadgets that a hypothetical injection could leverage; given no injectable sink exists, residual risk is low but the gadget surface is unanalyzed.

### Stored XSS via DB-Derived Data Bounded by CI Mock Data
Machine numbers/names and measurement labels originate from an external factory SQL Server; the CI target uses SPM_TEST_DATABASE=local mock data, so stored values could not be mutated to carry payloads during testing. Code analysis confirms these fields are html.escape()'d at every sink, so even attacker-influenced DB content would be neutralized, but live stored-XSS confirmation against a real DB was out of reach.

### U+2028/U+2029 Not Escaped in CARDS Serialization
web_main_page.py:91-93 uses json.dumps(ensure_ascii=False) which emits raw U+2028/U+2029; these are not an injection vector (pre-ES2019 engines would throw SyntaxError, a DoS not code execution; modern WebView2 accepts them), but the line was noted as a robustness gap rather than exploitable XSS.
