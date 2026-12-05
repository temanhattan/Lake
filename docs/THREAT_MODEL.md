# Lake threat model (Phase A review)

## Scope and assets

Lake stores personal conversation exports, generated summary cards, tags,
projects, SQLite full-text indexes, optional embeddings, configuration, and
backups. The browser UI and MCP server can retrieve this material. The database
and vector cache are local files, but any process running as the same user can
usually read or modify them.

## Trust boundaries

- **HTTP UI:** a browser talks to Lake over loopback HTTP. Imported content is
  untrusted and reaches JSON, search results, transcript rendering, and welcome
  cards.
- **Importers:** ChatGPT, Claude, and manual text parsers convert user-selected
  files into stored records. File structure and all strings remain untrusted.
- **MCP:** a local agent calls read-only tools over stdio. Retrieved chat text
  crosses into the agent's instruction context and must remain labeled as data.
- **Ollama:** optional model calls use the configured loopback endpoint. Chat
  transcripts sent for summarization or embedding are untrusted input to a model.
- **SQLite and vector cache:** application code reads and writes local files;
  the MCP connection is intended to be read-only. Filesystem permissions and
  device encryption remain outside Lake's control.
- **Repository and CI:** source, dependencies, test fixtures, and benchmark
  artifacts cross the developer/CI boundary. CI has repository read permission
  and currently uploads synthetic benchmark reports.

## Attacker types

- A person who supplies a malicious export or pasted transcript.
- A malicious conversation that attempts stored XSS or prompt injection.
- A hostile web page attempting to issue requests to the loopback service.
- Another local process or user with access to the same account or data files.
- A compromised dependency, developer workstation, CI action, or repository
  contributor.
- A local model that follows instructions embedded in historical chat text.

## Existing mitigations verified in source

- The HTTP server binds to `127.0.0.1`, checks Host on requests, rejects
  non-local Origin/Referer values, and requires Origin or Referer for POST.
- GET request connections use SQLite `mode=ro` plus `PRAGMA query_only=ON`;
  hybrid search's auxiliary connections are also opened read-only. State
  changing handlers are only on POST routes, which pass Host and Origin/Referer
  checks before reading bodies.
- Responses use `X-Content-Type-Options: nosniff` and `Cache-Control: no-store`.
  Imported fields used by current UI templates are generally escaped before
  insertion; transcript markdown is rendered as escaped text plus limited
  formatting rather than interpreted HTML.
- SQL operations use parameter binding for user-supplied values in the audited
  search/import paths.
- MCP opens SQLite with `mode=ro`, sets `PRAGMA query_only=ON`, caps serialized
  output at 16,000 characters, limits search to 10 rows, and limits excerpts to
  20 messages. Tool descriptions and response notices identify returned text as
  historical, untrusted data. Delimiter strings inside chat text are replaced.
- Model configuration validates Ollama and Lake bind hosts against loopback
  names. The current server's bind address is explicitly `127.0.0.1`.

## Residual risks and Phase A findings

### Medium: request bodies can be as large as 500 MB

`lake/web.py` reads up to 500,000,000 bytes into memory before parsing imports.
This is bounded, but large concurrent requests can exhaust memory and parsing
time. Reproduction: POST an `/api/import` request with a `Content-Length` and
body near 500 MB; the handler accepts the full read rather than returning 413.

### Low: malformed Content-Length is not returned as a controlled 400

`_body()` converts `Content-Length` with `int()` without handling `ValueError`.
Reproduction: send a state-changing POST with valid local Host/Origin and
`Content-Length: invalid`. The handler raises before its route-level JSON error
handling; the client does not receive Lake's structured JSON error response.

### Phase B: browser response policy

All responses now add the approved CSP, `Referrer-Policy: no-referrer`,
`X-Frame-Options: DENY`, COOP/CORP same-origin, a restrictive
`Permissions-Policy`, `X-Content-Type-Options: nosniff`, and `Cache-Control:
no-store`. API responses retain no-store. HSTS is not applicable to Lake's
plain HTTP loopback origin. The former inline theme bootstrap moved to
`lake/static/theme-init.js` so it is allowed by `script-src 'self'`.

The static HTML shells have no inline style attributes, inline event handlers,
or `javascript:` URLs. Runtime JavaScript still creates inline style values
that the exact `style-src 'self'` policy may block: `app.js:35` sets import
button `minWidth`; `enhancements.js:16` emits a style attribute for the empty
palette; `enhancements.js:18` emits inline SVG dimensions; `welcome.js:51` sets
tile tone/reveal variables; and `welcome.js:248-250` sets welcome transition
variables. No policy exception was added. Smallest fixes to review are: use a
CSS class for the busy button and empty palette; SVG width/height attributes or
classes for logo sizes; data attributes/classes and external CSS selectors for
welcome tiles; and the Web Animations API for the welcome transition. Browser
impact could not be verified here.

### Low: one static DOM sink interpolates an unset global without escaping

`lake/static/app.js:55` inserts `window.__lakeFeedback` into `innerHTML`. A
repository search found no assignment to this global, and the current feedback
click handler writes fixed outcome text with `textContent`; the imported-chat
fixture cannot control this value today. It is still a latent unsafe sink if a
future script assigns untrusted text. Reproduction for review: assign an HTML
payload to `window.__lakeFeedback` before the reader observer runs.

### Low: loader labels reach `innerHTML` without escaping

`lake/static/lake-loader.js:5` interpolates its `label` argument into
`innerHTML`. Current call sites use fixed labels from local app code, and
imported fields are not passed there in the inspected paths. Reproduction for
review: call `lakeLoader({label: '<img src=x onerror=alert(1)>'})` in a page
context. Convert this template to DOM text construction or escape the label.

### Phase B: loopback session authentication

By default, `lake serve` prints a one-time URL containing a random launch
token. The first valid visit exchanges it for a separate random, HttpOnly,
SameSite=Strict session cookie and redirects to `/`; `/api/` routes require
that cookie and use constant-time comparison. `session_auth = false` disables
this compatibility guard. This reduces access by other OS users and
browser-based attackers that cannot read the launch URL or cookie. It does not
defend against malware running as the same user, which can inspect the
terminal/browser process or use the user's existing browser session. The
launch URL contains a short-lived bearer secret until used, so avoid sharing
terminal output. The cookie is session-scoped and plain HTTP loopback means it
does not use the `Secure` attribute.

## Stored-XSS review coverage

`tests/test_stored_xss.py` imports a synthetic ChatGPT record containing script,
event-handler, `javascript:` URL, SVG, `srcdoc`, and Markdown/HTML payloads, plus
hostile title, tag, and project values. It asserts that JSON endpoints preserve
the data as JSON values, the static HTML shell contains no imported values, the
welcome metadata returns the hostile fields, and the static JavaScript escapes
the dynamic template fields reviewed. The test does not execute JavaScript in a
browser. Phase A source review found `innerHTML` at `app.js:18,24,26,29,30,32,38,55`,
`enhancements.js:16,17,18,21`, `lake-loader.js:5`, and `welcome.js:104,147,153`;
`insertAdjacentHTML` is used twice at `enhancements.js:20`. The content at
`app.js:18`, `app.js:26`, `app.js:29`, welcome empty-state markup, and static
design/welcome templates is constant or escaped. Dynamic search, reader,
duplicate, palette, and welcome-card fields are escaped in the reviewed paths.
`app.js:55` and `lake-loader.js:5` were the Phase A latent exceptions above.
Phase B now builds the feedback UI with DOM nodes and assigns feedback/loader
labels through `textContent`, removing both interpolations. No
`document.write`, `eval`, `new Function`, `outerHTML`, or `srcdoc` DOM sink was
found in the static JavaScript.

## Open questions

- Should Lake protect the loopback UI with a per-session token, given same-user
  local processes can already access its port?
- Should the project add an explicit CSP and stricter, configurable import-size
  limits?
- Should database protection rely on OS full-disk encryption or application
  encryption for portable backups?
- What platforms and clients must a keyring-backed unlock flow support?
