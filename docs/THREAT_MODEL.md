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

No CSP exception was added. Chrome 158 was exercised against an isolated,
synthetic 1,000-chat library. The browser recorded no CSP violations, failed
requests, JavaScript errors, or attempted external requests. The test covered
search snippets, transcript rendering, palette categories, project/tag values,
duplicates, imports, design-system loaders, welcome cards, and transitions.
The browser test exposed a command-palette Escape dismissal defect; the query
input now closes the dialog through the existing `closePalette()` helper.
Screenshots were visually inspected. The walkthrough script is
`tests/browser/run_security_csp.js`; it clearly skips if the existing Playwright
install or an installed browser is unavailable.

### Phase B: loopback session authentication

By default, `lake serve` prints a one-time URL containing a random launch
token to stdout. It expires after five minutes and can be exchanged only once.
The first valid visit exchanges it for a separate random, HttpOnly,
SameSite=Strict session cookie and redirects to `/`; invalid, expired, and
replayed tokens receive the same generic error. `/api/` routes require that
cookie and use constant-time comparison. `session_auth = false` disables this
compatibility guard. This reduces access by other OS users and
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

## HTTP and MCP route inventory

`tests/test_route_inventory.py` compares this classification with every route
branch in `Handler.do_GET`/`do_POST` and every registered MCP tool. Any added
route or tool requires an explicit classification. The associated HTTP/MCP
regression tests place synthetic fake credentials on every message-text path.

| HTTP route | Classification |
| --- | --- |
| `GET /`, `GET /welcome`, `GET /design-system`, `GET /static/` | no message text |
| `GET /api/search` | returns message text, redacted |
| `GET /api/welcome/tiles` | returns message text, redacted |
| `GET /api/duplicates` | returns message text, redacted |
| `GET /api/similar/<id>` | returns message text, redacted |
| `GET /api/chat/<id>` | returns message text, redacted |
| `GET /api/export/<id>` | returns message text, redacted |
| `GET /api/context/<job>` | returns message text, redacted |
| `GET /api/projects`, `GET /api/filters` | no message text |
| `GET /api/embedding-progress`, `GET /api/card-progress` | no message text |
| `POST /api/import`, `POST /api/import-preview` | no message text |
| `POST /api/embeddings/retry`, `POST /api/chat/<id>` | no message text |
| `POST /api/card/<id>` | returns message text, redacted (context action) |
| `POST /api/project` | no message text |

| MCP tool | Classification |
| --- | --- |
| `search_chats` | returns message text, redacted |
| `get_card` | returns message text, redacted |
| `get_context_block` | returns message text, redacted |
| `get_chat_excerpt` | returns message text, redacted |
| `list_projects`, `list_tags` | no message text |

HTTP JSON message outputs pass through `Handler._json` and its recursive
`redact_tree` transform, including search snippets/card summaries, transcript
messages, welcome summaries, duplicate/similar titles and summaries, and
context blocks. `/api/export/<id>` directly applies `redact_text` to titles
and message contents. MCP search, cards, context blocks, and excerpts pass
through `sanitize_text`/`delimited` or `_wrap`, then the output cap. Project
names, descriptions, and tags are user-supplied metadata, not conversation
message text; MCP labels those values as untrusted where returned.

`lake/backup.py` intentionally preserves original text in SQLite backups,
JSON export, and Markdown files. Backups are exempt from redaction and must be
protected as private data.

## Open questions

- CI verification and hash-pinned dependency lock generation remain pending
  the scoped GitHub and package-index checks.
- SQLCipher and keyring remain deferred; see
  [SECURITY_PROPOSALS.md](SECURITY_PROPOSALS.md). OS full-disk encryption is
  the current recommendation.
- Hash-pinned dependency lock generation remains approved but deferred until
  package-index access is explicitly available.
