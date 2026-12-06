import unittest
import statistics
import tempfile
import time

import numpy as np

from evaluation.synthetic import GOLD_QUERY_COUNT, generate_chats, gold_queries, text_vector
from evaluation.benchmark_metrics import (compare_baseline, exceeds_regression_floor, percentile,
                                          repeated_latency_metrics,
                                          retrieval_scores)


class SyntheticEvaluationTests(unittest.TestCase):
    def test_gold_set_has_fifty_unique_synthetic_targets(self):
        queries = gold_queries()
        self.assertEqual(len(queries), GOLD_QUERY_COUNT)
        self.assertEqual(len({item["query"] for item in queries}), GOLD_QUERY_COUNT)
        self.assertTrue(all(item["expected_source_ids"] for item in queries))
        self.assertEqual(len({item["query"] for item in queries}), GOLD_QUERY_COUNT)
        self.assertTrue(all("benchmarkmarker" in item["query"] for item in queries[:10]))
        self.assertTrue(all("benchmarkmarker" not in item["query"] for item in queries[10:]))
        self.assertTrue(all(len(item["expected_source_ids"]) == 5 for item in queries[10:]))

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
        self.assertFalse(exceeds_regression_floor(1.4, 1.0))
        self.assertTrue(exceeds_regression_floor(1.6, 1.0))
        base = {"sizes": {"1000": {
            "fts_search": {"p50_ms": 4, "p95_ms": 8},
            "semantic_search": {"p50_ms": 4, "p95_ms": 8},
            "hybrid_search": {"p50_ms": 4, "p95_ms": 8},
            "vector_scan_search": {"p50_ms": 4, "p95_ms": 8},
            "cold_start_ms": 100, "peak_traced_memory_mib": 10, "process_rss_mib": 20, "db_size_bytes": 1000,
            "import_chats_per_second": 100,
            "retrieval": {mode: {"recall_at_5": 1, "recall_at_10": 1, "mrr": 1, "ndcg_at_10": 1}
                          for mode in ("keyword", "semantic", "hybrid")},
        }}}
        current = {"sizes": {"1000": {
            "fts_search": {"p50_ms": 5, "p95_ms": 10},
            "semantic_search": {"p50_ms": 4, "p95_ms": 8},
            "hybrid_search": {"p50_ms": 4, "p95_ms": 8},
            "vector_scan_search": {"p50_ms": 4, "p95_ms": 8},
            "cold_start_ms": 100, "peak_traced_memory_mib": 10, "process_rss_mib": 20, "db_size_bytes": 1000,
            "import_chats_per_second": 100,
            "retrieval": {mode: {"recall_at_5": 1, "recall_at_10": 1, "mrr": 1, "ndcg_at_10": 1}
                          for mode in ("keyword", "semantic", "hybrid")},
        }}}
        self.assertEqual(compare_baseline(current, base), [])
        current["sizes"]["1000"]["fts_search"]["p50_ms"] = 6
        self.assertTrue(compare_baseline(current, base))
        current["sizes"]["1000"]["fts_search"]["p50_ms"] = 4.4
        self.assertEqual(compare_baseline(current, base), [])  # +0.4 ms is below the absolute floor
        current["sizes"]["1000"]["fts_search"]["p50_ms"] = 6
        current["sizes"]["1000"]["fts_search"]["p50_ms"] = 4
        current["sizes"]["1000"]["retrieval"]["hybrid"]["mrr"] = 0.9
        self.assertTrue(compare_baseline(current, base))


if __name__ == "__main__":
    unittest.main()


class VectorScanTests(unittest.TestCase):
    def test_semantic_search_returns_lexical_overlap_and_scans_every_vector(self):
        from lake.config import Config
        from lake.db import connect
        from lake.library import import_chats
        from lake.semantic_search import SemanticSearch
        from lake.vector_index import NumpyMemmapIndex

        with tempfile.TemporaryDirectory(prefix="lake-semantic-test-") as folder:
            db = connect(":memory:")
            target_text = "A rare lexicon artifact identifies the amber river issue."
            import_chats(db, [
                {"source": "manual", "source_id": "target", "title": "Amber river notes",
                 "messages": [{"role": "user", "content": target_text}]},
                {"source": "manual", "source_id": "distractor", "title": "Other notes",
                 "messages": [{"role": "user", "content": "This conversation concerns garden meals."}]},
            ])
            ids = {row["source_id"]: row["id"] for row in db.execute("SELECT id,source_id FROM chats")}
            vectors = []
            for source_id, text in (("target", target_text), ("distractor", "This conversation concerns garden meals.")):
                vectors.append((ids[source_id], 0, 0, "chunk", "test-hash", 96,
                                np.asarray(text_vector(text), dtype="<f4").tobytes(), source_id, "now"))
            db.executemany("""INSERT INTO embeddings
                (chat_id,message_start_idx,message_end_idx,kind,model_name,dim,vector,content_hash,created_at)
                VALUES(?,?,?,?,?,?,?,?,?)""", vectors)
            db.commit()

            class Embedder:
                def embedder(self, texts):
                    return [text_vector(text) for text in texts]

            index = NumpyMemmapIndex(folder)
            service = SemanticSearch(index, Embedder(), Config(db_path=":memory:", embedding_model="test-hash"))
            result = service.search(db, "rare lexicon artifact amber river", {}, "semantic", 10)["results"]
            self.assertTrue(result)
            self.assertEqual(result[0]["id"], ids["target"])
            self.assertEqual(int(index.matrix.shape[0]), 2)
            index.invalidate()
            db.close()

    def test_vector_scan_latency_increases_with_vector_count(self):
        from lake.db import connect
        from lake.vector_index import NumpyMemmapIndex

        def median_scan_ms(count):
            dimension = 512
            rng = np.random.default_rng(20261205 + count)
            vectors = rng.standard_normal((count, dimension), dtype=np.float32)
            db = connect(":memory:")
            chats = [(f"vector-{i}", "manual", None, f"Synthetic vector {i}", None,
                      None, None, "now", f"hash-{i}") for i in range(count)]
            db.executemany("""INSERT INTO chats
                (id,source,source_id,title,model_used,created_at,updated_at,imported_at,content_hash)
                VALUES(?,?,?,?,?,?,?,?,?)""", chats)
            rows = [(f"vector-{i}", 0, 0, "chunk", "scan-model", dimension,
                     vector.astype("<f4", copy=False).tobytes(), f"hash-{i}", "now")
                    for i, vector in enumerate(vectors)]
            db.executemany("""INSERT INTO embeddings
                (chat_id,message_start_idx,message_end_idx,kind,model_name,dim,vector,content_hash,created_at)
                VALUES(?,?,?,?,?,?,?,?,?)""", rows)
            db.commit()
            with tempfile.TemporaryDirectory(prefix="lake-vector-scan-") as folder:
                index = NumpyMemmapIndex(folder)
                query = rng.standard_normal(dimension, dtype=np.float32)
                index.search(db, query, "scan-model", {}, 10)  # warm the complete matrix
                self.assertEqual(int(index.matrix.shape[0]), count)
                samples = []
                for _ in range(7):
                    started = time.perf_counter()
                    index.search(db, query, "scan-model", {}, 10)
                    samples.append((time.perf_counter() - started) * 1000)
                index.invalidate()
            db.close()
            return statistics.median(samples)

        small = median_scan_ms(1000)
        large = median_scan_ms(10000)
        self.assertGreater(large, small, f"10k vectors did not scan more slowly than 1k ({small:.4f} vs {large:.4f} ms)")
