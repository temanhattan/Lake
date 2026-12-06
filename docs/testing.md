# Testing

## Unit suite

Install the hash-pinned development environment described in [docs/DEPENDENCIES.md](DEPENDENCIES.md), then run from the repository root:

    python -m unittest discover -s tests -v
    python scripts/repo_guards.py --tracked

## Browser verification

The optional Playwright harness uses a temporary database populated only with fictional conversations. It never opens `data/` or the user's configured library. Setup and evidence locations are described in [tests/browser/README.md](../tests/browser/README.md). The browser workflow is optional and runs only when CI is started with `workflow_dispatch`.

The committed README walkthrough and screenshots use synthetic UI data and show page content only. The current repository has no standalone script that recaptures those files directly into `docs/assets/readme/`; see the browser harness and [promo project instructions](../promo/README.md) before updating media. Never include address bars, launch URLs, real chat content, or user paths in screenshots.

## Performance and semantic evaluation

Reproduce the 1k/10k synthetic benchmark with `python scripts/benchmark_lake.py --sizes 1000 10000 --runs 3`. The deterministic feature-hash vectors measure harness latency and regression, not embedding quality. The optional semantic-quality evaluation requires a running local Ollama and already-installed models; do not download models as part of a test run. See [docs/BENCHMARKS.md](BENCHMARKS.md).
