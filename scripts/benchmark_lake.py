"""Reproduce synthetic import, search, startup, memory, and retrieval metrics.

Examples:
  python scripts/benchmark_lake.py --write-baseline
  python scripts/benchmark_lake.py --sizes 100000 --runs 3
  python scripts/benchmark_lake.py --check-baseline

All records and vectors are synthetic. Semantic metrics use deterministic local
feature hashing, not Ollama or a downloaded model.
"""
from __future__ import annotations

import argparse
import json
import platform
import statistics
import sys
import tempfile
import time
import tracemalloc
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import numpy as np

from evaluation.benchmark_metrics import MAX_REGRESSION, compare_baseline, percentile, retrieval_scores
from evaluation.synthetic import MODEL_NAME, VECTOR_DIM, generate_chats, gold_queries, text_vector
from lake.config import Config
from lake.db import connect
from lake.library import import_chats
from lake.semantic_search import SemanticSearch
from lake.vector_index import NumpyMemmapIndex

BASELINE_PATH = ROOT / "benchmarks" / "baseline.json"


class SyntheticEmbedder:
    def __call__(self, texts):
        return [text_vector(text) for text in texts]


def _write_vectors(db):
    rows = []
    for chat in db.execute("SELECT id,source_id,title FROM chats ORDER BY source_id"):
        messages = db.execute("SELECT idx,content FROM messages WHERE chat_id=? ORDER BY idx", (chat["id"],)).fetchall()
        content = "\n".join(message["content"] for message in messages)
        vector = text_vector(f"{chat['title']}\n{content}")
        rows.append((chat["id"], messages[0]["idx"], messages[-1]["idx"], "chunk", MODEL_NAME,
                     VECTOR_DIM, np.asarray(vector, dtype="<f4").tobytes(),
                     chat["source_id"], "2026-01-01T00:00:00+00:00", 0, content))
        if len(rows) >= 500:
            db.executemany("""INSERT INTO embeddings
                (chat_id,message_start_idx,message_end_idx,kind,model_name,dim,vector,content_hash,created_at,stale,text_content)
                VALUES(?,?,?,?,?,?,?,?,?,?,?)""", rows)
            rows.clear()
    if rows:
        db.executemany("""INSERT INTO embeddings
            (chat_id,message_start_idx,message_end_idx,kind,model_name,dim,vector,content_hash,created_at,stale,text_content)
            VALUES(?,?,?,?,?,?,?,?,?,?,?)""", rows)
    db.commit()


def benchmark_size(size, runs):
    with tempfile.TemporaryDirectory(prefix="lake-bench-") as folder:
        db_path = Path(folder) / "synthetic.db"
        cache_path = Path(folder) / "vectors"
        tracemalloc.start()
        db = connect(str(db_path))
        started = time.perf_counter()
        batch = []
        for chat in generate_chats(size):
            batch.append(chat)
            if len(batch) >= 100:
                result = import_chats(db, batch)
                if result["failed"]:
                    raise RuntimeError(f"synthetic import failed: {result['failed'][0]['reason']}")
                batch.clear()
        if batch:
            result = import_chats(db, batch)
            if result["failed"]:
                raise RuntimeError(f"synthetic import failed: {result['failed'][0]['reason']}")
        import_seconds = time.perf_counter() - started
        _write_vectors(db)
        service_config = Config(db_path=str(db_path), embedding_model=MODEL_NAME)
        index = NumpyMemmapIndex(cache_path)
        service = SemanticSearch(index, SyntheticEmbedder(), service_config)
        queries = gold_queries()
        expected_ids = {}
        for item in queries:
            row = db.execute("SELECT id FROM chats WHERE source_id=?", (item["expected_source_id"],)).fetchone()
            if not row:
                raise RuntimeError(f"gold chat missing: {item['expected_source_id']}")
            expected_ids[item["query"]] = row[0]

        # The cold-start figure is a fresh connection, first hybrid query, and
        # initial vector-index materialization against the completed DB.
        db.close()
        cold_started = time.perf_counter()
        cold_db = connect(str(db_path))
        cold_service = SemanticSearch(NumpyMemmapIndex(cache_path), SyntheticEmbedder(), service_config)
        cold_service.search(cold_db, queries[0]["query"], {"archived": False}, "hybrid", 10)
        cold_start_ms = (time.perf_counter() - cold_started) * 1000
        cold_db.close()
        db = connect(str(db_path))
        service = SemanticSearch(index, SyntheticEmbedder(), service_config)

        quality = {}
        for mode in ("keyword", "semantic", "hybrid"):
            details = []
            for item in queries:
                results = service.search(db, item["query"], {"archived": False}, mode, 10)["results"]
                ids = [row.get("id", row.get("chat_id")) for row in results]
                expected = expected_ids[item["query"]]
                details.append({"rank": ids.index(expected) + 1 if expected in ids else None})
            quality[mode] = retrieval_scores(details)

        latency = {}
        latency_queries = queries[:min(10, len(queries))]
        for mode, key in (("keyword", "fts_search"), ("semantic", "semantic_search"), ("hybrid", "hybrid_search")):
            run_p50, run_p95 = [], []
            for _ in range(runs):
                samples = []
                for item in latency_queries:
                    started = time.perf_counter()
                    service.search(db, item["query"], {"archived": False}, mode, 10)
                    samples.append((time.perf_counter() - started) * 1000)
                run_p50.append(statistics.median(samples))
                run_p95.append(percentile(samples, .95))
            latency[key] = {"p50_ms": round(statistics.median(run_p50), 3),
                            "p95_ms": round(statistics.median(run_p95), 3),
                            "runs": runs, "queries_per_run": len(latency_queries)}

        _, peak_bytes = tracemalloc.get_traced_memory()
        tracemalloc.stop()
        index.invalidate()
        db.close()
        db_size = db_path.stat().st_size
        return {
            **latency,
            "chats": size,
            "import_seconds": round(import_seconds, 3),
            "import_chats_per_second": round(size / import_seconds, 2),
            "db_size_bytes": db_size,
            "peak_traced_memory_mib": round(peak_bytes / 1024 / 1024, 3),
            "cold_start_ms": round(cold_start_ms, 3),
            "retrieval": quality,
            "semantic_backend": "numpy-memmap",
            "embedding_method": "synthetic deterministic feature hashing (no Ollama)",
        }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sizes", nargs="+", type=int, default=[1000, 10000], help="synthetic chat counts; 100000 is manual/nightly")
    parser.add_argument("--runs", type=int, default=3, help="latency repetitions; reported values are medians across runs")
    parser.add_argument("--write-baseline", action="store_true", help="write current results to benchmarks/baseline.json")
    parser.add_argument("--check-baseline", action="store_true", help="fail if a protected metric regresses by more than 25%%")
    parser.add_argument("--output", type=Path, help="optional JSON report path")
    args = parser.parse_args()
    if args.runs < 3:
        parser.error("--runs must be at least 3")
    if any(size < 1000 for size in args.sizes):
        parser.error("benchmark sizes must be at least 1000 chats")
    report = {
        "schema_version": 1,
        "environment": {"python": platform.python_version(), "platform": platform.platform(), "processor": platform.processor()},
        "threshold_relative": MAX_REGRESSION,
        "sizes": {str(size): benchmark_size(size, args.runs) for size in args.sizes},
    }
    rendered = json.dumps(report, indent=2, ensure_ascii=False) + "\n"
    print(rendered, end="")
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(rendered, encoding="utf-8")
    if args.write_baseline:
        BASELINE_PATH.parent.mkdir(parents=True, exist_ok=True)
        BASELINE_PATH.write_text(rendered, encoding="utf-8")
    if args.check_baseline:
        baseline = json.loads(BASELINE_PATH.read_text(encoding="utf-8"))
        failures = compare_baseline(report, baseline)
        if failures:
            print("Benchmark regression gate failed:\n" + "\n".join(f"- {failure}" for failure in failures), file=sys.stderr)
            return 1
        print(f"Benchmark regression gate passed (maximum relative regression {MAX_REGRESSION:.0%}).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
