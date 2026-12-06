# Changelog

Notable changes are recorded here. This project follows a small pre-1.0 release cadence; unreleased work is listed separately.

## Unreleased

### Added

- Synthetic 1k and 10k benchmark generation, retrieval metrics, environment metadata, and a median-based regression gate.
- A full-scan NumPy vector benchmark path and documented feature-hash evaluation limits.
- Hash-pinned runtime, development, and browser dependency locks; CI installs them with `--require-hashes`.
- Integrity-checked SQLite backup and restore, including manifest verification before restore.
- A threat model, route inventory, redaction coverage, importer limits, and loopback browser verification.

### Security

- Bound HTTP request sizes, validate Host and Origin/Referer, enforce read-only GET connections, and add strict response headers and CSP.
- Harden imported content rendering and parsers; add default session authentication with a five-minute, single-use launch token.
- Keep MCP database access read-only, cap output, label retrieved chat text as untrusted, and redact common credentials at output boundaries.

### CI and documentation

- Run the unit suite on Windows and Ubuntu with Python 3.11 and 3.12, scan for secrets, and report synthetic benchmark results.
- Add dependency, benchmark, privacy, import, MCP, and security documentation.

## 0.1.0 - 2026-11-04

- First packaged release of Lake.
- Added pinned test dependencies and CI coverage for Windows and Ubuntu.
- Hardened localhost host, origin, and CSRF request checks.
- Added `lake serve`, `lake import`, and `lake backup` commands.
