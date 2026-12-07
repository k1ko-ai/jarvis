"""Text embeddings for memory search (D-14).

The default is a local model, ``intfloat/multilingual-e5-small`` (384 dimensions) in its
int8-quantized ONNX build (``Xenova/multilingual-e5-small``, run by fastembed): it handles
Russian, Uzbek and English in one vector space, runs on the laptop's CPU and sends nothing
to a provider. Measured on this 8 GB laptop: +~450 MB RAM, a query in ~50 ms, 200 facts in
~1.7 s, the same ranking as the full-precision model on the synthetic ru/uz/en set. The
files are kept in ``<data_dir>/models``; the first use downloads them once (~120 MB).

e5 models expect the prefixes ``query: `` for search text and ``passage: `` for stored
text. Loading takes about a second, so it happens lazily on a worker thread; if the
model cannot be loaded, memory search runs on full-text only and ``/health`` says so.
"""

from __future__ import annotations

import asyncio
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

import numpy as np
import structlog

log = structlog.get_logger("jarvis.memory")

E5_SMALL = "multilingual-e5-small-int8"  # stored with every vector: a new model means re-index
E5_SMALL_SOURCE = "Xenova/multilingual-e5-small"
E5_SMALL_FILE = "onnx/model_quantized.onnx"
E5_SMALL_DIM = 384


@dataclass(frozen=True)
class Thresholds:
    """Similarity cut-offs. They depend on the model: each model spreads cosine similarity
    differently, so they are calibrated per embedder (D-14)."""

    duplicate: float  # candidates for "same / refines / contradicts"
    identical: float  # same fact without asking a model
    relevant_floor: float  # a vector hit is never relevant below this
    relevant_margin: float  # …and must be within this of the best hit
    fts_min: float  # a word match whose meaning is further off than this is incidental
    score_floor: float  # similarity that counts as 0 in the ranking score


# multilingual-e5-small compresses similarity upwards. Measured on synthetic ru/uz/en pairs:
# unrelated 0.73–0.85, paraphrases 0.96–0.997, contradictions 0.95–0.97 (vectors cannot tell
# those two apart: the fast model judges). Questions vs the right fact 0.73–0.90, vs unrelated
# facts up to 0.82: only the ranking separates them, hence floor + margin.
E5_THRESHOLDS = Thresholds(
    duplicate=0.93,
    identical=0.985,
    relevant_floor=0.80,
    relevant_margin=0.06,
    fts_min=0.75,
    score_floor=0.75,
)


class Embedder(Protocol):
    name: str
    dim: int
    thresholds: Thresholds

    async def embed_queries(self, texts: list[str]) -> np.ndarray: ...

    async def embed_passages(self, texts: list[str]) -> np.ndarray: ...

    def status(self) -> str: ...


def normalize(matrix: np.ndarray) -> np.ndarray:
    norms = np.linalg.norm(matrix, axis=1, keepdims=True)
    norms[norms == 0] = 1.0
    result: np.ndarray = (matrix / norms).astype(np.float32)
    return result


class FastEmbedE5:
    """multilingual-e5-small (int8) through fastembed (onnxruntime, CPU)."""

    name = E5_SMALL
    dim = E5_SMALL_DIM
    thresholds = E5_THRESHOLDS

    def __init__(self, cache_dir: Path, threads: int | None = 2) -> None:
        self._cache_dir = cache_dir
        self._threads = threads
        self._model: Any = None
        self._error: str | None = None
        self._lock = threading.Lock()

    def status(self) -> str:
        if self._error:
            return "unavailable"
        return "ready" if self._model is not None else "not_loaded"

    def _load(self) -> Any:
        with self._lock:
            if self._model is not None:
                return self._model
            if self._error:
                raise RuntimeError(self._error)
            try:
                from fastembed import TextEmbedding
                from fastembed.common.model_description import ModelSource, PoolingType

                known = {m.get("model") for m in TextEmbedding.list_supported_models()}
                if E5_SMALL_SOURCE not in known:
                    TextEmbedding.add_custom_model(
                        model=E5_SMALL_SOURCE,
                        pooling=PoolingType.MEAN,
                        normalization=True,
                        sources=ModelSource(hf=E5_SMALL_SOURCE),
                        dim=E5_SMALL_DIM,
                        model_file=E5_SMALL_FILE,
                    )
                self._cache_dir.mkdir(parents=True, exist_ok=True)
                self._model = TextEmbedding(
                    E5_SMALL_SOURCE, cache_dir=str(self._cache_dir), threads=self._threads
                )
                log.info("embedder_loaded", model=E5_SMALL)
                return self._model
            except Exception as exc:
                self._error = type(exc).__name__
                log.warning("embedder_unavailable", model=E5_SMALL, error_type=self._error)
                raise RuntimeError(self._error) from exc

    def _embed(self, texts: list[str]) -> np.ndarray:
        model = self._load()
        vectors = np.asarray(list(model.embed(texts, batch_size=16)), dtype=np.float32)
        return normalize(vectors.reshape(len(texts), self.dim))

    async def embed_queries(self, texts: list[str]) -> np.ndarray:
        return await asyncio.to_thread(self._embed, [f"query: {t}" for t in texts])

    async def embed_passages(self, texts: list[str]) -> np.ndarray:
        return await asyncio.to_thread(self._embed, [f"passage: {t}" for t in texts])

    async def warm_up(self) -> None:
        try:
            await self.embed_queries(["warm up"])
        except RuntimeError:
            pass
