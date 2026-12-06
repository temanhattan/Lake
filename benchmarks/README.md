# Synthetic Lake benchmarks

From the repository root, one command reproduces the 1k/10k import, database,
search-latency, memory, cold-start, and retrieval-quality report:

```powershell
python scripts/benchmark_lake.py --sizes 1000 10000 --runs 3
```

The 50-query retrieval evaluation reports recall@5, recall@10, MRR, and
nDCG@10 for keyword, semantic, and hybrid search. Semantic evaluation uses
deterministic synthetic feature-hash vectors so it needs no Ollama service and
makes no network requests. It measures benchmark-harness retrieval behavior,
but the semantic and hybrid figures measure latency and regression only; their
retrieval scores are not an embedding-quality result. Track 3 will add an
optional Ollama-backed evaluation using models already installed locally,
without downloading models.

To compare against the checked-in synthetic baseline and apply p50 35%/+1 ms,
cold-start 35%/+0.5 ms, and p95 65%/+5 ms latency gates, 25% size/memory and import-throughput gates,
and no-retrieval-regression gate.

```powershell
python scripts/benchmark_lake.py --sizes 1000 10000 --runs 3 --check-baseline
```

To regenerate the baseline on the current machine:

```powershell
python scripts/benchmark_lake.py --sizes 1000 10000 --runs 3 --write-baseline
```

The separate 100k manual/nightly run uses the same metrics and evaluation:

```powershell
python scripts/benchmark_lake.py --sizes 100000 --runs 3 --output benchmarks/100k-results.json
```

The temporary database and vector cache are removed automatically. The memory
metrics include Python-traced peak allocation and current process RSS. The
traced metric excludes native SQLite, NumPy, and other process allocations.
The report records CPU model, logical core count,
RAM, OS, Python, direct runtime dependency versions, and references
`environment-lock.txt` for the full `pip freeze --all` set. Latency reports are
based on the median of three samples for each query; p50/p95 summarize those
per-query medians.

The CI benchmark job is report-only while its runner-specific baseline is
pending. On `workflow_dispatch`, its JSON report is uploaded as the
`lake-ci-baseline-ubuntu-py311` artifact; it is not committed automatically.
See [docs/BENCHMARKS.md](../docs/BENCHMARKS.md) for baseline findings and the
import-throughput issue tracked for Track 2.
