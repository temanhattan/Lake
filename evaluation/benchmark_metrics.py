"""Dependency-free aggregation and regression checks for benchmark reports."""
import math
import statistics


MAX_REGRESSION = 1.25
MAX_LATENCY_REGRESSION = 1.35
MAX_LATENCY_P95_REGRESSION = 1.65
REGRESSION_METRICS = (
    "fts_search.p50_ms", "fts_search.p95_ms",
    "semantic_search.p50_ms", "semantic_search.p95_ms",
    "hybrid_search.p50_ms", "hybrid_search.p95_ms",
    "vector_scan_search.p50_ms", "vector_scan_search.p95_ms",
    "cold_start_ms", "peak_traced_memory_mib", "process_rss_mib", "db_size_bytes",
)
MIN_PERFORMANCE_METRICS = ("import_chats_per_second",)
QUALITY_METRICS = (
    "retrieval.keyword.recall_at_5", "retrieval.keyword.recall_at_10",
    "retrieval.keyword.mrr", "retrieval.keyword.ndcg_at_10",
    "retrieval.semantic.recall_at_5", "retrieval.semantic.recall_at_10",
    "retrieval.semantic.mrr", "retrieval.semantic.ndcg_at_10",
    "retrieval.hybrid.recall_at_5", "retrieval.hybrid.recall_at_10",
    "retrieval.hybrid.mrr", "retrieval.hybrid.ndcg_at_10",
)


def percentile(values, fraction):
    ordered = sorted(values)
    index = min(len(ordered) - 1, max(0, math.ceil(len(ordered) * fraction) - 1))
    return ordered[index]


def repeated_latency_metrics(samples_by_query):
    """Take each query's median across runs, then summarize workload latency."""
    query_medians = [statistics.median(samples) for samples in samples_by_query if samples]
    return round(statistics.median(query_medians), 3), round(percentile(query_medians, .95), 3)


def exceeds_regression_floor(current, baseline, floor_ms=0.5, multiplier=MAX_LATENCY_REGRESSION):
    """Only gate latency increases that are both material and over the relative limit."""
    increase = current - baseline
    return increase >= floor_ms and current > baseline * multiplier


def retrieval_scores(details):
    count = len(details)
    ranks = [row["rank"] for row in details]
    return {
        "queries": count,
        "recall_at_5": round(sum(rank is not None and rank <= 5 for rank in ranks) / count, 4),
        "recall_at_10": round(sum(rank is not None and rank <= 10 for rank in ranks) / count, 4),
        "mrr": round(sum(1 / rank if rank else 0 for rank in ranks) / count, 4),
        "ndcg_at_10": round(sum(1 / math.log2(rank + 1) if rank and rank <= 10 else 0 for rank in ranks) / count, 4),
    }


def _metric(report, dotted):
    value = report
    for key in dotted.split("."):
        value = value[key]
    return value


def compare_baseline(current, baseline):
    failures = []
    for size_key, metrics in current["sizes"].items():
        old = baseline.get("sizes", {}).get(size_key)
        if old is None:
            failures.append(f"{size_key}: missing from baseline")
            continue
        for name in REGRESSION_METRICS:
            new_value, old_value = _metric(metrics, name), _metric(old, name)
            if old_value is not None and new_value is not None and (name.endswith(".p50_ms") or name.endswith(".p95_ms") or name == "cold_start_ms"):
                multiplier = MAX_LATENCY_P95_REGRESSION if name.endswith(".p95_ms") else MAX_LATENCY_REGRESSION
                floor_ms = 5.0 if name.endswith(".p95_ms") else 1.0 if name.endswith(".p50_ms") else 0.5
                if exceeds_regression_floor(new_value, old_value, floor_ms=floor_ms, multiplier=multiplier):
                    failures.append(f"{size_key} {name}: {new_value:.3f} > {multiplier:.2f} × {old_value:.3f} and +{floor_ms:g} ms")
            elif old_value is not None and new_value is not None and old_value and new_value > old_value * MAX_REGRESSION:
                failures.append(f"{size_key} {name}: {new_value:.3f} > {MAX_REGRESSION:.2f} × {old_value:.3f}")
        for name in MIN_PERFORMANCE_METRICS:
            new_value, old_value = _metric(metrics, name), _metric(old, name)
            if old_value is not None and new_value is not None and old_value and new_value < old_value * (1 - (MAX_REGRESSION - 1)):
                failures.append(f"{size_key} {name}: {new_value:.3f} is over 25% below {old_value:.3f}")
        for name in QUALITY_METRICS:
            new_value, old_value = _metric(metrics, name), _metric(old, name)
            if new_value is not None and old_value is not None and new_value < old_value:
                failures.append(f"{size_key} {name}: {new_value:.4f} regressed from {old_value:.4f}")
    return failures
