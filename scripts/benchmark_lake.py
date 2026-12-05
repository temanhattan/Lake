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
import ctypes
import json
import os
import platform
import sys
import tempfile
import time
import tracemalloc
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import numpy as np

from evaluation.benchmark_metrics import (MAX_REGRESSION, compare_baseline,
                                          repeated_latency_metrics,
                                          retrieval_scores)
from evaluation.synthetic import MODEL_NAME, VECTOR_DIM, generate_chats, gold_queries, text_vector
from lake.config import Config
from lake.db import connect
from lake.library import import_chats
from lake.semantic_search import SemanticSearch
from lake.vector_index import NumpyMemmapIndex

BASELINE_PATH = ROOT / "benchmarks" / "baseline.json"


class SyntheticEmbedder:
    def embedder(self, texts):
        return [text_vector(text) for text in texts]


class CountingNumpyMemmapIndex(NumpyMemmapIndex):
    """Expose the number of matrix rows scored by each exact vector query."""
    def __init__(self, cache_path):
        super().__init__(cache_path)
        self.last_scanned = 0

    def search(self, *args, **kwargs):
        hits = super().search(*args, **kwargs)
        self.last_scanned = int(self.matrix.shape[0]) if self.matrix is not None else 0
        return hits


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


def _total_ram_bytes():
    if os.name == "nt":
        class MemoryStatus(ctypes.Structure):
            _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong),
                        ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                        ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                        ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
                        ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]
        status = MemoryStatus()
        status.dwLength = ctypes.sizeof(status)
        if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
            return int(status.ullTotalPhys)
    try:
        return int(os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES"))
    except (AttributeError, OSError, ValueError):
        return None


def _cpu_model():
    model = platform.processor().strip()
    if model:
        return model
    cpuinfo = Path("/proc/cpuinfo")
    if cpuinfo.is_file():
        for line in cpuinfo.read_text(encoding="utf-8", errors="replace").splitlines():
            if line.lower().startswith(("model name", "hardware")) and ":" in line:
                return line.split(":", 1)[1].strip()
    return platform.machine() or "not reported"


def _process_rss_bytes():
    """Return current process RSS using Windows APIs or procfs, without deps."""
    if os.name == "nt":
        from ctypes import wintypes
        class ProcessMemoryCounters(ctypes.Structure):
            _fields_ = [
                ("cb", wintypes.DWORD), ("PageFaultCount", wintypes.DWORD),
                ("PeakWorkingSetSize", ctypes.c_size_t), ("WorkingSetSize", ctypes.c_size_t),
                ("QuotaPeakPagedPoolUsage", ctypes.c_size_t), ("QuotaPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t), ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                ("PagefileUsage", ctypes.c_size_t), ("PeakPagefileUsage", ctypes.c_size_t),
                ("PrivateUsage", ctypes.c_size_t),
            ]
        counters = ProcessMemoryCounters()
        counters.cb = ctypes.sizeof(counters)
        try:
            kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
            psapi = ctypes.WinDLL("psapi", use_last_error=True)
            kernel32.GetCurrentProcess.argtypes = []
            kernel32.GetCurrentProcess.restype = wintypes.HANDLE
            psapi.GetProcessMemoryInfo.argtypes = [wintypes.HANDLE, ctypes.POINTER(ProcessMemoryCounters), wintypes.DWORD]
            psapi.GetProcessMemoryInfo.restype = wintypes.BOOL
            process = kernel32.GetCurrentProcess()
            ok = psapi.GetProcessMemoryInfo(process, ctypes.byref(counters), counters.cb)
            return int(counters.WorkingSetSize) if ok else None
        except (AttributeError, OSError):
            return None
    statm = Path("/proc/self/statm")
    if statm.is_file():
        try:
            resident_pages = int(statm.read_text(encoding="ascii").split()[1])
            return resident_pages * os.sysconf("SC_PAGE_SIZE")
        except (OSError, ValueError, IndexError):
            return None
    try:
        import resource
        rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        return int(rss if platform.system() == "Darwin" else rss * 1024)
    except (ImportError, AttributeError, OSError, ValueError):
        return None


def environment_metadata():
    direct = {}
    for package in ("numpy", "mcp", "pydantic"):
        try:
            direct[package] = version(package)
        except PackageNotFoundError:
            direct[package] = "not installed"
    return {
        "os": platform.platform(),
        "python": platform.python_version(),
        "cpu_model": _cpu_model(),
        "logical_cores": os.cpu_count(),
        "ram_bytes": _total_ram_bytes(),
        "pinned_runtime_dependencies": direct,
        "resolved_environment_lock": "environment-lock.txt",
    }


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
        index = CountingNumpyMemmapIndex(cache_path)
        service = SemanticSearch(index, SyntheticEmbedder(), service_config)
        queries = gold_queries()
        expected_ids = {}
        for item in queries:
            marks = ",".join("?" for _ in item["expected_source_ids"])
            rows = db.execute(f"SELECT id FROM chats WHERE source_id IN ({marks})", item["expected_source_ids"]).fetchall()
            if len(rows) != len(item["expected_source_ids"]):
                raise RuntimeError(f"gold chat missing for query: {item['query']}")
            expected_ids[item["query"]] = {row[0] for row in rows}
        vector_count = db.execute("SELECT COUNT(*) FROM embeddings WHERE model_name=? AND stale=0", (MODEL_NAME,)).fetchone()[0]
        vector_dimensions = [row[0] for row in db.execute(
            "SELECT DISTINCT dim FROM embeddings WHERE model_name=? AND stale=0 ORDER BY dim", (MODEL_NAME,))]

        # The cold-start figure is a fresh connection, first hybrid query, and
        # initial vector-index materialization against the completed DB.
        db.close()
        cold_start_samples = []
        for cold_run in range(runs):
            cold_started = time.perf_counter()
            cold_db = connect(str(db_path))
            cold_index = CountingNumpyMemmapIndex(cache_path / f"cold-{cold_run}")
            cold_service = SemanticSearch(cold_index, SyntheticEmbedder(), service_config)
            cold_service.search(cold_db, queries[0]["query"], {"archived": False}, "hybrid", 10)
            cold_service.index.invalidate()
            cold_db.close()
            cold_start_samples.append((time.perf_counter() - cold_started) * 1000)
        cold_start_ms = round(float(np.median(cold_start_samples)), 3)
        db = connect(str(db_path))
        service = SemanticSearch(index, SyntheticEmbedder(), service_config)

        quality = {}
        semantic_query_results = []
        for mode in ("keyword", "semantic", "hybrid"):
            details = []
            for query_index, item in enumerate(queries):
                results = service.search(db, item["query"], {"archived": False}, mode, 10)["results"]
                ids = [row.get("id", row.get("chat_id")) for row in results]
                relevant = expected_ids[item["query"]]
                relevant_ranks = [ids.index(chat_id) + 1 for chat_id in relevant if chat_id in ids]
                rank = min(relevant_ranks) if relevant_ranks else None
                details.append({"rank": rank})
                if mode == "semantic":
                    semantic_query_results.append({
                        "query_index": query_index,
                        "expected_chat_count": len(relevant),
                        "returned_count": len(results),
                        "best_relevant_rank": rank,
                        "vectors_scored": index.last_scanned,
                    })
            quality[mode] = retrieval_scores(details)

        latency = {}
        latency_queries = queries
        for mode, key in (("keyword", "fts_search"), ("semantic", "semantic_search"), ("hybrid", "hybrid_search")):
            samples_for_mode = latency_queries if mode == "keyword" else queries[:5] + queries[10:15]
            samples_by_query = [[] for _ in samples_for_mode]
            for _ in range(runs):
                for query_index, item in enumerate(samples_for_mode):
                    started = time.perf_counter()
                    service.search(db, item["query"], {"archived": False}, mode, 10)
                    samples_by_query[query_index].append((time.perf_counter() - started) * 1000)
            p50_ms, p95_ms = repeated_latency_metrics(samples_by_query)
            latency[key] = {"p50_ms": p50_ms,
                            "p95_ms": p95_ms,
                            "runs": runs, "queries_per_run": len(samples_for_mode)}

        scan_samples_by_query = [[] for _ in latency_queries]
        for _ in range(runs):
            for query_index, item in enumerate(latency_queries):
                query_vector = text_vector(item["query"])
                started = time.perf_counter()
                index.search(db, query_vector, MODEL_NAME, {}, 10)
                scan_samples_by_query[query_index].append((time.perf_counter() - started) * 1000)
        scan_p50, scan_p95 = repeated_latency_metrics(scan_samples_by_query)
        latency["vector_scan_search"] = {
            "p50_ms": scan_p50, "p95_ms": scan_p95,
            "runs": runs, "queries_per_run": len(latency_queries),
        }

        _, peak_bytes = tracemalloc.get_traced_memory()
        rss_bytes = _process_rss_bytes()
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
            "process_rss_mib": round(rss_bytes / 1024 / 1024, 3) if rss_bytes is not None else None,
            "cold_start_ms": cold_start_ms,
            "retrieval": quality,
            "vector_path": {
                "backend": index.name,
                "vector_count": vector_count,
                "dimensions": vector_dimensions,
                "semantic_query_results": semantic_query_results,
            },
            "embedding_method": "synthetic deterministic feature hashing (no Ollama)",
        }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sizes", nargs="+", type=int, default=[1000, 10000], help="synthetic chat counts; 100000 is manual/nightly")
    parser.add_argument("--runs", type=int, default=3, help="latency repetitions; reported values are medians across runs")
    parser.add_argument("--write-baseline", action="store_true", help="write current results to benchmarks/baseline.json")
    parser.add_argument("--check-baseline", action="store_true", help="apply latency (p50 35%%/+1 ms; cold-start 35%%/+0.5 ms; p95 65%%/+5 ms), throughput/size (25%%), and retrieval gates")
    parser.add_argument("--check-report", type=Path, help="check an existing report against the baseline without rerunning benchmarks")
    parser.add_argument("--output", type=Path, help="optional JSON report path")
    args = parser.parse_args()
    if args.runs < 3:
        parser.error("--runs must be at least 3")
    if any(size < 1000 for size in args.sizes):
        parser.error("benchmark sizes must be at least 1000 chats")
    if args.check_report and not args.check_baseline:
        parser.error("--check-report requires --check-baseline")
    if args.check_report and args.write_baseline:
        parser.error("--check-report cannot be combined with --write-baseline")
    if args.check_report:
        report = json.loads(args.check_report.read_text(encoding="utf-8"))
    else:
        report = {
            "schema_version": 1,
            "environment": environment_metadata(),
            "regression_limit_multiplier": MAX_REGRESSION,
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
        print("Benchmark regression gate passed (latency: p50 35%/+1 ms, cold-start 35%/+0.5 ms, p95 65%/+5 ms; throughput and size: 25%; retrieval: no regression).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
