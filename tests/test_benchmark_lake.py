import unittest

from evaluation.synthetic import GOLD_QUERY_COUNT, generate_chats, gold_queries, text_vector
from evaluation.benchmark_metrics import (compare_baseline, percentile,
                                          repeated_latency_metrics,
                                          retrieval_scores)


class SyntheticEvaluationTests(unittest.TestCase):
    def test_gold_set_has_fifty_unique_synthetic_targets(self):
        queries = gold_queries()
        self.assertEqual(len(queries), GOLD_QUERY_COUNT)
        self.assertEqual(len({item["query"] for item in queries}), GOLD_QUERY_COUNT)
        self.assertEqual(len({item["expected_source_id"] for item in queries}), GOLD_QUERY_COUNT)

    def test_generator_is_repeatable_and_varies_sources_and_shapes(self):
        first = list(generate_chats(50))
        second = list(generate_chats(50))
        self.assertEqual(first, second)
        self.assertEqual({chat["source"] for chat in first}, {"manual", "chatgpt", "claude", "markdown"})
        self.assertGreater(len({len(chat["messages"]) for chat in first}), 1)
        self.assertTrue(any("```python" in message["content"] for chat in first for message in chat["messages"]))
        self.assertTrue(any("benchmarkmarker" in message["content"] for chat in first for message in chat["messages"]))

    def test_feature_hash_vectors_are_deterministic(self):
        self.assertEqual(text_vector("fictional code sample"), text_vector("fictional code sample"))
        self.assertEqual(len(text_vector("sample")), 96)

    def test_metrics_and_relative_regression_gate(self):
        scores = retrieval_scores([{"rank": 1}, {"rank": 6}, {"rank": None}])
        self.assertEqual(scores["recall_at_5"], 0.3333)
        self.assertEqual(scores["recall_at_10"], 0.6667)
        self.assertEqual(percentile([1, 2, 3, 4], .95), 4)
        self.assertEqual(repeated_latency_metrics([[1, 90, 1], [2, 2, 2], [10, 10, 10]]), (2, 10))
        base = {"sizes": {"1000": {
            "fts_search": {"p50_ms": 4, "p95_ms": 8},
            "semantic_search": {"p50_ms": 4, "p95_ms": 8},
            "hybrid_search": {"p50_ms": 4, "p95_ms": 8},
            "cold_start_ms": 100, "peak_traced_memory_mib": 10, "db_size_bytes": 1000,
            "import_chats_per_second": 100,
            "retrieval": {mode: {"recall_at_5": 1, "recall_at_10": 1, "mrr": 1, "ndcg_at_10": 1}
                          for mode in ("keyword", "semantic", "hybrid")},
        }}}
        current = {"sizes": {"1000": {
            "fts_search": {"p50_ms": 5, "p95_ms": 10},
            "semantic_search": {"p50_ms": 4, "p95_ms": 8},
            "hybrid_search": {"p50_ms": 4, "p95_ms": 8},
            "cold_start_ms": 100, "peak_traced_memory_mib": 10, "db_size_bytes": 1000,
            "import_chats_per_second": 100,
            "retrieval": {mode: {"recall_at_5": 1, "recall_at_10": 1, "mrr": 1, "ndcg_at_10": 1}
                          for mode in ("keyword", "semantic", "hybrid")},
        }}}
        self.assertEqual(compare_baseline(current, base), [])
        current["sizes"]["1000"]["fts_search"]["p50_ms"] = 6
        self.assertTrue(compare_baseline(current, base))
        current["sizes"]["1000"]["fts_search"]["p50_ms"] = 4
        current["sizes"]["1000"]["retrieval"]["hybrid"]["mrr"] = 0.9
        self.assertTrue(compare_baseline(current, base))


if __name__ == "__main__":
    unittest.main()
