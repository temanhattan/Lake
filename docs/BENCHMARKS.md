# Lake benchmark findings

## Synthetic baseline

Reproduce the local 1k/10k report with:

```powershell
python scripts/benchmark_lake.py --sizes 1000 10000 --runs 3
```

The committed report is [benchmarks/baseline.json](../benchmarks/baseline.json).
It was collected on Windows 10, Python 3.11.9, an Intel64 Family 6 Model 158
CPU, 12 logical cores, and 16,975,994,880 bytes of RAM. The full package set
used is in [benchmarks/environment-lock.txt](../benchmarks/environment-lock.txt).

| Chats | FTS p50/p95 ms | Semantic p50/p95 ms | Hybrid p50/p95 ms | Vector scan p50/p95 ms | Import chats/s | RSS MiB |
|---:|---:|---:|---:|---:|---:|---:|
| 1,000 | 0.964 / 2.764 | 215.255 / 234.129 | 220.215 / 233.719 | 2.016 / 3.868 | 153.53 | 52.086 |
| 10,000 | 0.823 / 5.350 | 155.838 / 169.000 | 160.723 / 169.437 | 4.241 / 4.413 | 45.64 | 74.789 |

The memory report also includes Python-traced peaks of 2.890 MiB and 10.309 MiB.
Traced allocations exclude native SQLite and NumPy memory; process RSS includes
those allocations. The RSS field is current RSS at the end of the timed query
work, not the peak RSS for an isolated child process.

## Semantic path diagnosis

The first benchmark reported 0/50 semantic recall and roughly 0.05 ms semantic
latency at both corpus sizes. Those numbers were invalid: the benchmark adapter
was callable but exposed no `.embedder` method, which `SemanticSearch` invokes.
The search layer caught that exception and returned no semantic results. The
old timing measured this fast failure, and the NumPy vector index scored zero
vectors.

The corrected benchmark uses the NumPy memmap fallback directly; `sqlite-vec`
is not installed in the declared dependency set. Each chat has one 96-dimensional
vector. The 1k and 10k database tables contain 1,000 and 10,000 vectors,
respectively. Every semantic query returns 10 results and the scan counter
confirms 1,000 or 10,000 vectors scored per query.

Raw vector-scan p50 rose from 2.016 ms at 1k to 4.241 ms at 10k (about 2.1×).
This regenerated run shows high host variance: end-to-end semantic p50 measured
215.255 ms at 1k and 155.838 ms at 10k. The service asks
the index for at least 1,000 candidates, then builds snippets for that candidate
set; this fixed candidate floor adds substantial time at both sizes and masks
some of the vector scan's scaling in the end-to-end number.

The gold set has 10 strong token-overlap queries and 40 paraphrase queries.
Semantic recall@10 is 0.18 at 1k and 0.08 at 10k, while hybrid recall@10 is
0.30 and 0.20. These values validate that synthetic retrieval results are
non-empty and track changes in this deterministic feature-hash harness. They
are not embedding-quality measurements. Track 3 may add an optional Ollama
evaluation using models already installed locally; it must not download models.

## Regression gate

Latency regressions fail only when both conditions hold: p50 exceeds 35% and
increases by at least 1 ms, cold-start median exceeds 35% and increases by at
least 0.5 ms, or p95 exceeds 65% and increases by at least 5 ms. Cold-start
latency is the median of three independent cache builds.
The p95 absolute floor accounts for measured 3 ms swings in low-latency
FTS tails. The
initial 25% cutoff flagged a 27% hybrid p50 swing; a later run showed p95
swings of 60% for FTS and 41% for semantic search on this same machine. The
wider p95 margin accounts for that small-sample tail variance. Import throughput has a
25% decrease threshold; retrieval metrics may not regress. Search latency,
vector-scan latency, cold start, memory, and database size are checked against
the baseline.

## Known issue for Track 2: import throughput

The initial Track 0 run measured about 293 chats/s at 1k and 51.6 chats/s at
10k: throughput fell about 5.7× for 10× the data. The latest regenerated
baseline measured 153.53 and 45.64 chats/s; the exact ratio varies with host
load, but it remains a material scale concern.
The benchmark uses Lake's real per-chat importer and FTS indexing. Track 2
should investigate this path; it was not changed in Track 0.

### Track 2 known issue: query time outside vector scan

At 1k–10k, semantic and hybrid p50 measurements ranged roughly 155–215 ms,
while the direct NumPy vector scan took about 2–4 ms. The vector scan therefore
accounts for only about 1–2% of the measured end-to-end latency; roughly 98%
is outside that scan. End-to-end p50 was sometimes lower at 10k than at 1k,
pointing to substantial fixed per-query costs and run-to-run host variance.
Potential costs to profile include memmap open/index load, embedder setup, and
result/snippet hydration. These are investigation leads, not verified causes.
Across recorded runs, semantic p50 varied approximately 124–226 ms and hybrid
p50 approximately 127–243 ms. Track 2 should profile and reduce these costs;
no query-path optimization was made here.

## CI behavior and baseline

Before the addendum, the `benchmark` job ran on `ubuntu-latest` with Python
3.11, installed `requirements.txt`, and compared its results to the committed
Windows baseline using `--check-baseline`. The baseline existed, so that check
would have been blocking and could have failed on cross-platform or runner
variance; the workflow was not run here.

The job is now report-only (`continue-on-error: true`) and uploads its report.
On `workflow_dispatch`, the artifact is named
`lake-ci-baseline-ubuntu-py311`; the JSON is not committed. No CI measurements
were generated or committed in this change. A dedicated baseline per runner OS
and Python version is likely needed before making CI comparisons blocking.
