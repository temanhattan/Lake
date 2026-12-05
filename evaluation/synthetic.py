"""Deterministic synthetic Lake conversations and retrieval gold queries."""
from __future__ import annotations

import hashlib
import re


MODEL_NAME = "lake-synthetic-hash-v1"
VECTOR_DIM = 96
GOLD_QUERY_COUNT = 50
SOURCES = ("manual", "chatgpt", "claude", "markdown")

TOPICS = (
    ("sqlite query planning", "composite index", "database"),
    ("python csv cleanup", "blank records", "data processing"),
    ("local web server", "loopback binding", "networking"),
    ("regular expression logs", "timestamp parsing", "observability"),
    ("markdown code export", "fenced blocks", "documentation"),
    ("async task queue", "retry scheduling", "backend"),
    ("browser keyboard access", "focus management", "frontend"),
    ("vector search ranking", "cosine similarity", "retrieval"),
    ("sqlite database backup", "integrity verification", "storage"),
    ("json schema validation", "malformed input", "security"),
)


def synthetic_chat(index: int) -> dict:
    """Return one fictional conversation with varied, repeatable structure."""
    if index >= 100 and index % 50 == 0:
        near_copy = synthetic_chat(index - 1)
        near_copy["source_id"] = f"synthetic-{index:06d}"
        near_copy["title"] += " nearby variant"
        near_copy["created_at"] = f"2026-{index % 12 + 1:02d}-{index % 27 + 1:02d}T12:00:00+00:00"
        near_copy["messages"] = [*near_copy["messages"],
                                 {"role": "assistant", "content": "Additional synthetic cross-check for the same issue."}]
        return near_copy
    topic, detail, area = TOPICS[index % len(TOPICS)]
    marker = f"benchmarkmarker{index:06d}" if index < GOLD_QUERY_COUNT else None
    source = SOURCES[index % len(SOURCES)]
    title = f"{topic.title()} notes {index:06d}"
    opening = f"I am working on {topic} for {area}. The current concern is {detail}."
    if marker:
        opening += f" Reference {marker} identifies this synthetic evaluation conversation."
    messages = [
        {"role": "user", "content": opening},
        {"role": "assistant", "content": f"Start by measuring {detail}, then make one small change and compare the result."},
    ]
    if index % 3 != 0:
        messages.extend([
            {"role": "user", "content": f"The environment has {1 + index % 8} services and a sample of {20 + index % 180} records. What should I check next?"},
            {"role": "assistant", "content": f"Inspect {topic}, keep a small reproducible example, and record the outcome. " + ("word " * (12 + index % 70))},
        ])
    if index % 5 == 0:
        messages.append({"role": "assistant", "content": "```python\nfor record in records:\n    validate(record)\n```"})
    if index % 17 == 0:
        messages.append({"role": "user", "content": "Follow-up: preserve the original input and report failures without stopping the batch."})
    if index % 23 == 0 and index >= GOLD_QUERY_COUNT:
        # Near-duplicate shaped distractors retain the topic but differ in content.
        messages.append({"role": "assistant", "content": f"Related note: {topic} can also be reviewed with a different sample size."})
    return {
        "source": source,
        "source_id": f"synthetic-{index:06d}",
        "title": title,
        "model_used": ("synthetic-chat-model" if index % 2 else None),
        "created_at": f"2026-{index % 12 + 1:02d}-{index % 27 + 1:02d}T12:00:00+00:00",
        "messages": messages,
    }


def generate_chats(size: int):
    if size < GOLD_QUERY_COUNT:
        raise ValueError(f"size must be at least {GOLD_QUERY_COUNT} for the retrieval gold set")
    for index in range(size):
        yield synthetic_chat(index)


def gold_queries() -> list[dict]:
    """Queries are resolved to actual chat IDs after importing the corpus."""
    return [
        {"query": f"benchmarkmarker{i:06d} {TOPICS[i % len(TOPICS)][1]}",
         "expected_source_id": f"synthetic-{i:06d}"}
        for i in range(GOLD_QUERY_COUNT)
    ]


def text_vector(text: str, dim: int = VECTOR_DIM) -> list[float]:
    """Build a stable feature-hash vector for offline benchmark/eval runs."""
    vector = [0.0] * dim
    for token in re.findall(r"[\w]+", text.casefold(), flags=re.UNICODE):
        digest = hashlib.blake2b(token.encode("utf-8"), digest_size=8).digest()
        value = int.from_bytes(digest[:4], "little")
        slot = value % dim
        vector[slot] += 1.0 if digest[4] & 1 else -1.0
    return vector
