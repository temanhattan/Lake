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
not the quality of a production embedding model.

To compare against the checked-in synthetic baseline and apply the 25% relative
latency/size/memory regression gate, 25% import-throughput decrease gate, and
no-retrieval-regression gate:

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
metric is Python-traced peak allocation; it does not include all native NumPy
or SQLite allocations.
