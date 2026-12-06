# Contributing to Lake

Thanks for helping improve Lake. Keep changes focused, describe the behavior they change, and use synthetic conversations in tests, examples, screenshots, and benchmarks. Never commit a real export, database, backup, token, or private path.

## Development setup

Lake requires Python 3.11 or newer. From a checkout, create and activate a virtual environment, then install the locked development set:

**Windows (PowerShell)**

    python -m venv .venv
    .\.venv\Scripts\Activate.ps1
    python -m pip install --require-hashes -r locks/requirements-dev.lock

**macOS and Linux**

    python3.11 -m venv .venv
    . .venv/bin/activate
    python -m pip install --require-hashes -r locks/requirements-dev.lock

Do not edit requirements.txt or requirements-dev.txt to work around a lock. See [docs/DEPENDENCIES.md](docs/DEPENDENCIES.md) for the refresh procedure.

## Checks

Run the unit suite and tracked-path guard before opening a pull request:

    python -m unittest discover -s tests -v
    python scripts/repo_guards.py --tracked

The synthetic performance report and regression gate are documented in [docs/BENCHMARKS.md](docs/BENCHMARKS.md). Do not compare measurements without their environment metadata. The optional browser harness is in [tests/browser/README.md](tests/browser/README.md); install its dependencies from locks/requirements-browser.lock and use only its fictional fixture database. Do not use real Lake data for tests or screenshots.

## Change style

Use a focused branch from the current master and small commits with the existing style, such as `docs: clarify import limits`, `fix(search): preserve filters`, or `test(security): cover hostile titles`. Include tests for behavior changes, update the relevant documentation, and call out security, privacy, or performance effects.

Changes to import parsing, HTTP routes, redaction, session authentication, backup/restore, or MCP access deserve focused regression tests. Keep the loopback-only runtime boundary intact. Do not add dependencies or model downloads without explicit approval. CI uses the hash-pinned locks and runs on Windows and Ubuntu with Python 3.11 and 3.12.

Before submitting, review `git status --short` and the staged file list. Confirm fixtures are synthetic and no local database, WAL/SHM file, browser token, screenshot with browser chrome, or generated output is included.
