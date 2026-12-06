# Welcome browser verification

This harness uses Playwright only for development verification. It starts Lake's HTTP handler against a temporary SQLite database populated with fictional chats and creates a separate fictional database for endpoint timing. It never opens `data/lake.db` or any configured user library.

## Run

From the repository root, install the pinned development and browser dependencies:

    python -m pip install --require-hashes -r locks/requirements-dev.lock -r locks/requirements-browser.lock
    python -m playwright install chromium ffmpeg
    python tests/browser/run_welcome.py

The browser install downloads browser binaries; it is not part of Lake's runtime dependencies. If Chromium is unavailable, the runner also tries installed Chrome and Edge. In PowerShell, set `$env:LAKE_BROWSER_CHANNEL='chrome'` or `msedge` to select a channel. FFmpeg is needed for the video recording check; screenshots and assertions can run without it, but the recording check cannot pass.

Evidence is written to `design-research/welcome-evidence/` (ignored by Git): fictional light/dark, desktop/mobile screenshots; keyboard focus and scroll views; a Playwright recording; and a JSON request/performance report. Comparison sheets are created only when prior `welcome-before-*` captures exist. The runner updates the ignored local report at `design-research/reports/WELCOME-VERIFICATION.md` from its JSON result. It exits nonzero if a browser assertion fails.

The security walkthrough is `node tests/browser/run_security_csp.js`; it uses a loopback-only fixture server and synthetic hostile content. It requires the existing Playwright installation in `promo/node_modules`; the Python browser lock does not install this Node package. Review captures before committing any media, and never include real conversation data, browser chrome, local paths, or tokenized URLs.
