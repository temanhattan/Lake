# Security proposals (decision required; no dependencies added)

These options record decisions and proposals. No packages were installed and
no user configuration or database files were modified.

## Decision record (Phase B approval)

- **SQLCipher:** deferred. Recommend OS-level full-disk encryption for now,
  with the limitation that it does not protect an unlocked device or portable
  backups copied elsewhere.
- **Keyring:** deferred with SQLCipher; do not add the dependency until an
  application-managed encryption key is approved.
- **Fuzzing library:** declined. Use deterministic stdlib randomized tests
  with fixed seeds.
- **`pip-audit`:** CI only. Do not install or run it locally. The proposed CI
  step must install it from the package index at workflow time and access its
  advisory source; CI network availability remains required. The existing CI
  dependency job already runs `pip-audit` after installing development
  requirements; this phase does not run it locally.
- **Repository guards:** implemented as a stdlib staged-path pre-commit hook
  and a tracked-path CI check. The hook is enabled in this checkout with
  `git config core.hooksPath .githooks`.
- **Session authentication:** implemented with a stdlib, one-time launch token
  exchanged for an HttpOnly, SameSite=Strict cookie. It is enabled by default
  and can be disabled for local clients with `session_auth = false`. The
  loopback HTTP cookie omits `Secure`; same-user processes remain in scope.
- **Hash-pinned lockfile:** approved in principle, but do not generate it in
  this phase because compilation and hash resolution require package-index
  access. Proposed commands to review at the Phase B boundary:

  ```powershell
  python -m pip install pip-tools
  pip-compile --generate-hashes --resolver=backtracking --output-file=requirements.lock requirements.txt
  ```

  These commands are not being run now. The generated file would be additive;
  the existing `requirements.txt` would remain untouched.

| Proposal | What it adds | Dependency or network need | Compatibility impact | Decision needed |
|---|---|---|---|---|
| SQLCipher | Encrypts the SQLite database while it is closed and in use, including chat text and indexes. | SQLCipher Python binding/native library; package installation and platform-specific builds. No runtime network needed. | Existing `sqlite3` files are not transparently readable; requires encrypted database creation or export/import migration. Backups and maintenance tools must use SQLCipher. | Approve SQLCipher packaging and a migration/rollback design, or prefer OS-level disk encryption. |
| OS-level encryption | Uses BitLocker, FileVault, or Linux disk encryption to protect the device and its Lake data directory at rest. | No Lake dependency; OS setup only. No application network need. | No schema or file-format change. Does not protect while logged in, from same-user processes, or when an unencrypted backup is copied elsewhere. | Is full-disk encryption an acceptable default for Lake's threat model and backup workflow? |
| Keyring-managed key | Stores a database encryption key in the platform credential store instead of a config file. | A keyring library and an installed OS credential service; dependency installation only. No runtime network required. | Headless/server use and CI become harder; first-run unlock, key rotation, recovery, and backup restore need platform-specific behavior. | Approve a keyring dependency and define recovery/key-loss behavior. |
| Per-session UI auth token | Implemented with one-time URL exchange and an HttpOnly, SameSite=Strict cookie. | Python stdlib `secrets`; no dependency or network call. | Compatible browser UI uses the printed launch URL; local API clients can disable it. Same-user processes can still inspect local state. | Implemented; retain or disable for compatible clients. |
| Hash-pinned dependency lock | Makes installs reproducible and detects package artifact substitution using pinned versions and hashes. | No runtime dependency. Lock generation and installation need package-index access unless all wheels are already cached. | Platform-specific hashes/wheels need maintenance; current requirements-based installs become lockfile-driven. | Approve the supported Python/OS matrix and commit a generated hash lock. |
| `pip-audit` | Checks installed or locked Python packages against published vulnerability advisories. | Adds a development tool; advisory database access requires network in CI or an offline database snapshot. | No runtime impact, but CI can fail on newly published advisories and needs a triage policy. | Approve the tool and network policy for its advisory feed. |
| Import fuzzing | Exercises parsers with malformed/randomized exports to find crashes and resource issues. | The current Phase B plan can use deterministic stdlib randomized tests with no dependency. Hypothesis or Atheris would add a package; Atheris may need native build support. | Stdlib approach is portable but has less mutation and shrinking support. Third-party fuzzers add setup and CI runtime. | Start with seeded stdlib tests, or approve an optional fuzzing dependency and target platforms. |
