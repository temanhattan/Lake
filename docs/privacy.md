# Privacy

- Lake binds its HTTP server to `127.0.0.1` by default. Chats, indexes, and settings are stored on this machine.
- Lake has no telemetry or hosted service calls. Optional Ollama requests go to the configured loopback URL when you ask for local generation or semantic search.
- The MCP server uses stdio and opens SQLite read-only. Secret redaction is enabled by default for MCP results; archived chats are excluded.

The secret-warning scan flags likely credentials for review. It does not edit imported messages. ChatGPT/Claude exports and pasted transcripts are processed locally. See [Ollama setup](ollama.md) and [read-only MCP](mcp.md) for the requests those optional features make.
# Output redaction

Lake redacts common credential formats at HTTP JSON, Markdown export, context,
and MCP output boundaries. This is best-effort pattern matching: it can miss
unknown formats and can redact text that resembles a credential. Set
`redact_secrets = false` only when exact transcript fidelity is required.
MCP has a separate `mcp_redact_secrets` compatibility setting. Redaction does
not alter the locally stored source transcript.

## Backup and restore

`python -m lake backup [DIRECTORY]` writes a SQLite snapshot, JSON and Markdown
exports, and a SHA-256 manifest. Existing output files are preserved unless
`--overwrite` is supplied. Restore with `python -m lake restore DIRECTORY`
to the configured database path, or provide a destination path. Restore checks
the manifest hashes and SQLite integrity before atomically installing the
database. An existing target requires `--overwrite`.
