"""A deterministic stand-in for the e5 embedder: no model download in tests or CI.

Bag of word stems (first five letters) hashed into 256 buckets. Texts that share words are
close, the same text is identical; it knows nothing about meaning or translation, so tests
that need real multilingual similarity run against the real model only on the owner's PC.
"""

from __future__ import annotations

import hashlib
import re

import numpy as np

from app.memory.embedder import Thresholds, normalize

# Bag-of-words cosine is the share of shared stems: unrelated texts score near 0.
HASH_THRESHOLDS = Thresholds(
    duplicate=0.93,
    identical=0.985,
    relevant_floor=0.25,
    relevant_margin=0.5,
    fts_min=0.0,
    score_floor=0.0,
)


class HashEmbedder:
    name = "test-hash-256"
    dim = 256
    thresholds = HASH_THRESHOLDS

    def __init__(self) -> None:
        self.calls = 0

    def status(self) -> str:
        return "ready"

    def _vector(self, text: str) -> np.ndarray:
        vector = np.zeros(self.dim, dtype=np.float32)
        for word in re.findall(r"\w+", text.lower()):
            if len(word) < 3:
                continue
            digest = hashlib.sha256(word[:5].encode()).digest()
            vector[int.from_bytes(digest[:2], "big") % self.dim] += 1.0
        if not vector.any():
            vector[0] = 1.0
        return vector

    async def _embed(self, texts: list[str]) -> np.ndarray:
        self.calls += 1
        return normalize(np.vstack([self._vector(t) for t in texts]))

    async def embed_queries(self, texts: list[str]) -> np.ndarray:
        return await self._embed(texts)

    async def embed_passages(self, texts: list[str]) -> np.ndarray:
        return await self._embed(texts)


class OtherHashEmbedder(HashEmbedder):
    """Same vectors under another model name: simulates switching the embedding model."""

    name = "test-hash-256-v2"
