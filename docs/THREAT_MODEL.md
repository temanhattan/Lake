# Lake threat model (Phase B)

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
- Responses use the approved strict CSP, `X-Content-Type-Options: nosniff`,
  `Cache-Control: no-store`, Referrer-Policy, frame denial, same-origin COOP /
  CORP, and a restrictive Permissions-Policy. Imported fields used by current
  UI templates are escaped before insertion; transcript markdown is rendered
  as escaped text plus limited formatting rather than interpreted HTML.
- SQL operations use parameter binding for user-supplied values in the audited
  search/import paths.
- MCP opens SQLite with `mode=ro`, sets `PRAGMA query_only=ON`, caps serialized
  output at 16,000 characters, limits search to 10 rows, and limits excerpts to
  20 messages. Tool descriptions and response notices identify returned text as
  historical, untrusted data. Delimiter strings inside chat text are replaced.
- Model configuration validates Ollama and Lake bind hosts against loopback
  names. The current server's bind address is explicitly `127.0.0.1`.

## Residual risks and Phase B findings

### Medium: strict CSP may block runtime style updates

The approved `style-src 'self'` policy is active. Runtime JavaScript still
sets style values at `lake/static/app.js:35` (busy import button min-width),
`enhancements.js:16` (empty palette padding), `enhancements.js:18` (logo SVG
dimensions), `welcome.js:51` (tile tone/reveal variables), and
`welcome.js:248-250` (welcome transitions). Browser impact could not be
verified. Smallest fixes: replace fixed styles with CSS classes, use SVG
width/height attributes or classes for dimensions, represent tile hues with
classes/data attributes plus external CSS, and use the Web Animations API for
the welcome transition. The policy has not been weakened.

### Low: same-user processes retain broad access

The one-time launch URL and session cookie protect ordinary browser requests
from unrelated local origins and users who cannot see Lake's terminal. Malware
or another process running as the same user can still inspect the process,
browser profile, or SQLite files. Reproduction: read the local database file
with same-user permissions. OS disk encryption reduces offline exposure; it
does not isolate an unlocked account.

### Low: credential redaction is heuristic

HTTP JSON, Markdown export, context, and MCP outputs redact common key formats
by pattern. Unknown formats can pass through, and ordinary text resembling a
credential can be redacted. Redaction is configurable and does not alter stored
source text.

### Informational: import resource bounds are finite but nontrivial

Each HTTP request is capped by the configured import size (default 50 MB) and
copied to a temporary file in chunks. JSON bodies are capped at 1 MB. Parser
limits include 100,000 messages per chat, 2 MB per text field, depth 80, and
ZIP limits of 100 entries, 50 MB expanded size, and 100:1 compression ratio.
These limits bound individual requests; repeated requests can still consume
CPU and temporary storage.

### Phase B: browser response policy

All responses now add the approved CSP, `Referrer-Policy: no-referrer`,
`X-Frame-Options: DENY`, COOP/CORP same-origin, a restrictive
`Permissions-Policy`, `X-Content-Type-Options: nosniff`, and `Cache-Control:
no-store`. API responses retain no-store. HSTS is not applicable to Lake's
plain HTTP loopback origin. The former inline theme bootstrap moved to
`lake/static/theme-init.js` so it is allowed by `script-src 'self'`.

The static HTML shells have no inline style attributes, inline event handlers,
or `javascript:` URLs. The flagged sites classify as follows:

- `app.js:35` assigns `button.style.minWidth` from JavaScript. This is an
  element.style property assignment (group a); it was left intact.
- `welcome.js:248-250` calls `page.style.setProperty` from JavaScript. These
  are element.style property assignments (group a); they were left intact.
- `enhancements.js:16` previously emitted a literal style attribute for the
  empty palette (group b). It now uses `.palette-empty` in external CSS.
- `enhancements.js:18` previously emitted a literal style attribute for
  design-system SVG dimensions (group b). It now uses SVG width/height
  attributes.
- `welcome.js:51` previously emitted a literal style attribute for tile hue
  and reveal timing (group b). It now uses a data attribute, finite CSS hue
  selectors, and reveal-delay classes in external CSS.

No CSP exception was added. Browser behavior remains unverified.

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
browser. Source review found `innerHTML` at `app.js:18,24,26,29,30,32,38`,
`enhancements.js:16,17,18,21`, `lake-loader.js:5`, and `welcome.js:104,147,153`;
`insertAdjacentHTML` is used twice at `enhancements.js:20`. The content at
`app.js:18`, `app.js:26`, `app.js:29`, welcome empty-state markup, and static
design/welcome templates is constant or escaped. Dynamic search, reader,
duplicate, palette, and welcome-card fields are escaped in the reviewed paths.
Phase B now builds the feedback UI with DOM nodes and assigns feedback/loader
labels through `textContent`, removing the latent interpolations. No
`document.write`, `eval`, `new Function`, `outerHTML`, or `srcdoc` DOM sink was
found in the static JavaScript.

## Message-output redaction inventory

- `/api/search` (keyword, semantic, and hybrid snippets plus card summaries),
  `/api/chat/<id>`, `/api/welcome/tiles`, `/api/duplicates`, `/api/similar/<id>`,
  project/filter JSON, and `/api/context/<job>` all pass through `Handler._json`,
  which recursively applies `redact_tree` when `redact_secrets` is enabled.
- `/api/card/<id>` POST context responses also use `_json`; generated context
  job results use the same JSON wrapper when polled.
- `/api/export/<id>` is the non-JSON HTTP exception: it applies `redact_text`
  directly to the title and every message before writing Markdown.
- MCP search snippets and summaries, cards, projects, and tags pass through
  `_wrap`; context blocks and chat excerpts use `delimited`, which applies the
  same shared patterns. The MCP output cap is applied after these transforms.
- `lake/backup.py` intentionally preserves original text in the SQLite backup,
  JSON export, and Markdown files; backups are the documented redaction
  exception and should be protected as private data.

The shared JSON-wrapper and direct export paths have regression tests. The
complete output inventory is documented here because a source-level test cannot
reliably infer whether a future arbitrary response field contains message text.

## Open questions

- The strict CSP's runtime style effects need browser verification and the
  listed style updates need CSS/DOM changes.
- SQLCipher and keyring remain deferred; see
  [SECURITY_PROPOSALS.md](SECURITY_PROPOSALS.md). OS full-disk encryption is
  the current recommendation.
- Hash-pinned dependency lock generation remains approved but deferred until
  package-index access is explicitly available.
