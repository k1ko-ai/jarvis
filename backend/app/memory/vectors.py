"""Vector search over ``memory_embeddings`` (MEMORY_ARCHITECTURE §5, D-14, D-15).

Vectors are stored encrypted (AES-256-GCM, bound to the item id), so ranking happens in the
process: the workspace's active, still-valid vectors are decrypted and ranked with numpy.
Exact (brute force) search is fast enough for the tens of thousands of items a personal
memory holds. Every search is scoped to one workspace.

sqlite-vec was the planned SQL-side store; it cannot rank ciphertext, and the owner asked for
memory encrypted at rest, so it is not used (D-15).
"""

from __future__ import annotations

from typing import Any

import numpy as np
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.clock import now_iso
from app.db.models import MemoryEmbedding
from app.memory.crypto import MemoryCipher

_FILTER = """
  FROM memory_embeddings e JOIN memory_items m ON m.id = e.item_id
 WHERE m.workspace_id = :ws AND e.model = :model AND m.status IN ({statuses})
   AND (m.valid_until IS NULL OR m.valid_until > :now)
"""


def _status_params(statuses: tuple[str, ...]) -> tuple[str, dict[str, Any]]:
    names = [f"s{i}" for i in range(len(statuses))]
    return ", ".join(f":{n}" for n in names), dict(zip(names, statuses, strict=True))


class EncryptedVectorStore:
    name = "numpy-encrypted"

    def __init__(self, cipher: MemoryCipher) -> None:
        self.cipher = cipher

    def seal(self, item_id: str, vector: np.ndarray) -> bytes:
        return self.cipher.encrypt_bytes(np.asarray(vector, dtype=np.float32).tobytes(), item_id)

    def open(self, item_id: str, blob: bytes) -> np.ndarray:
        return np.frombuffer(self.cipher.decrypt_bytes(blob, item_id), dtype=np.float32)

    async def upsert(self, session: AsyncSession, item_id: str, model: str, vector: np.ndarray) -> None:
        row = await session.get(MemoryEmbedding, item_id)
        blob = self.seal(item_id, vector)
        if row is None:
            session.add(
                MemoryEmbedding(
                    item_id=item_id, model=model, dim=len(vector), vector=blob, created_at=now_iso()
                )
            )
        else:
            row.model, row.dim, row.vector, row.created_at = model, len(vector), blob, now_iso()

    async def vectors_of(self, session: AsyncSession, item_ids: list[str]) -> dict[str, np.ndarray]:
        if not item_ids:
            return {}
        rows = await session.execute(
            select(MemoryEmbedding.item_id, MemoryEmbedding.vector).where(
                MemoryEmbedding.item_id.in_(item_ids)
            )
        )
        return {item_id: self.open(item_id, blob) for item_id, blob in rows.all()}

    async def search(
        self,
        session: AsyncSession,
        workspace_id: str,
        model: str,
        query: np.ndarray,
        k: int,
        statuses: tuple[str, ...] = ("active",),
    ) -> list[tuple[str, float]]:
        """(item id, cosine similarity) best first."""
        if not workspace_id:
            raise ValueError("workspace_id is required")
        placeholders, params = _status_params(statuses)
        rows = (
            await session.execute(
                text("SELECT e.item_id, e.vector" + _FILTER.format(statuses=placeholders)),
                {"ws": workspace_id, "model": model, "now": now_iso(), **params},
            )
        ).all()
        if not rows:
            return []
        matrix = np.vstack([self.open(item_id, blob) for item_id, blob in rows])
        q = np.asarray(query, dtype=np.float32)
        norms = np.linalg.norm(matrix, axis=1) * (np.linalg.norm(q) or 1.0)
        norms[norms == 0] = 1.0
        similarity = (matrix @ q) / norms
        order = np.argsort(-similarity)[:k]
        return [(rows[i][0], float(similarity[i])) for i in order]
