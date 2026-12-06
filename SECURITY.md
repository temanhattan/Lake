# Security policy

## Report a vulnerability privately

Use [GitHub's private vulnerability reporting form](https://github.com/temanhattan/Lake/security/advisories/new). Private vulnerability reporting is enabled for this repository. Do not post exploitable details, real conversation exports, database files, or launch/session tokens in a public issue.

Please include the affected Lake version, operating system and Python version, the smallest safe reproduction you can provide, and the impact you observed. Use synthetic content wherever possible.

## Supported versions

The current default branch is maintained. The latest tagged release is v0.1.0; no older release line is maintained. Lake is pre-1.0, so users should expect security fixes and compatibility changes to land on the current branch before a later tagged release.

## Response expectations

Lake is maintained by one person. There is no guaranteed response or remediation timeframe. Reports are reviewed when the maintainer is available; confirmed issues will be prioritized according to severity and practical impact, with an advisory or fix published when appropriate.

## Scope and known limits

Lake is designed for a single local user. Malware or another process running as the same OS user can access the user's files, browser session, and process memory. Credential redaction is best-effort pattern matching and can miss unfamiliar formats. Backups preserve original text. See [docs/THREAT_MODEL.md](docs/THREAT_MODEL.md) for the full threat model.
