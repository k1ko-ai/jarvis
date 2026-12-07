"""Long-term memory: write pipeline, hybrid retrieval and re-indexing (MEMORY_ARCHITECTURE §4–5).

Write: secret/CG-1 scan → dedupe (vector ≥ the model's duplicate threshold, same workspace, then the
``fast`` model judges) → policy → one transaction (encrypted item + encrypted vector + blind FTS
tokens) → audit. Retrieval: FTS5 top 30 ∪ vector top 30 → workspace/status/validity filter →
weighted score → MMR → token budget → ``<memory>`` block. Every function takes a workspace id;
there is no cross-workspace search here.

Encryption (D-15): ``content`` and ``subject`` are stored as ciphertext. Loaded items get their
plaintext through ``set_committed_value``, which SQLAlchemy does not count as a change, so a
later flush (status, access count) never writes plaintext back. New text only enters the
database through ``_seal``. Without the key (``locked``) memory is neither read nor written.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any, Literal

import numpy as np
import structlog
from sqlalchemy import bindparam, func, select, text
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm.attributes import set_committed_value

from app.core.clock import new_id, now_iso, parse_iso
from app.db.models import MemoryItem, Workspace
from app.memory import commands, extract, scan
from app.memory.crypto import STEM_STOP, DecryptError, MemoryCipher, words
from app.memory.embedder import Embedder
from app.memory.extract import Candidate
from app.memory.vectors import EncryptedVectorStore
from app.repositories.scoped import MemoryRepository
from app.services import audit
from app.services.llm_registry import LLMRegistry

log = structlog.get_logger("jarvis.memory")

DAILY_AUTO_LIMIT = 20
IMPLICIT_ACTIVE_CONFIDENCE = 0.8
CANDIDATES_PER_SOURCE = 30
DEFAULT_BUDGET_TOKENS = 1500
MMR_LAMBDA = 0.7
WEIGHTS = {"vec": 0.45, "bm25": 0.25, "recency": 0.15, "importance": 0.10, "access": 0.05}
RECENCY_HALF_LIFE_DAYS = 90

SourceType = Literal["user_explicit", "user_implicit", "task_result", "document", "web", "feedback"]
Action = Literal[
    "created",
    "pending_review",
    "duplicate",
    "superseded",
    "rejected_secret",
    "rejected_client_data",
    "unavailable",
]


class MemoryLocked(Exception):
    """The memory key is missing: encrypted memory can be neither read nor written."""


@dataclass
class WriteResult:
    action: Action
    item: MemoryItem | None = None
    replaced_id: str | None = None
    detail: str | None = None


@dataclass
class Hit:
    item: MemoryItem
    score: float
    similarity: float | None = None
    bm25: float | None = None
    vector: np.ndarray | None = field(default=None, repr=False)


def estimate_tokens(value: str) -> int:
    return len(value) // 3 + 1


def _normalized(value: str) -> str:
    return re.sub(r"[\W_]+", " ", value.lower()).strip()


def query_words(query: str) -> list[str]:
    return [w for w in dict.fromkeys(words(query)) if len(w) >= 3 and w not in STEM_STOP][:24]


def format_block(hits: list[Hit]) -> str:
    lines = ["<memory>"]
    for hit in hits:
        item = hit.item
        date = (item.updated_at or item.created_at)[:10]
        lines.append(
            f"[{item.kind}, {item.type}, {item.category}, {date}, {item.source_type}, "
            f"conf {item.confidence:.1f}] {item.content}"
        )
    lines.append("</memory>")
    return "\n".join(lines)


class MemoryService:
    def __init__(
        self,
        embedder: Embedder | None,
        cipher: MemoryCipher | None,
        registry: LLMRegistry | None = None,
        *,
        lock_reason: str | None = None,
    ) -> None:
        self.embedder = embedder
        self.cipher = cipher
        self.store = EncryptedVectorStore(cipher) if cipher else None
        self.registry = registry
        self.lock_reason = None if cipher else (lock_reason or "key_missing")

    @property
    def available(self) -> bool:
        return self.cipher is not None

    def _require(self) -> tuple[MemoryCipher, EncryptedVectorStore]:
        if self.cipher is None or self.store is None:
            raise MemoryLocked(self.lock_reason or "key_missing")
        return self.cipher, self.store

    # ------------------------------------------------------------ encryption

    def _seal(self, item: MemoryItem, content: str, subject: str | None) -> None:
        """Encrypt the text into the row; keep plaintext on the instance without dirtying it."""
        cipher, _ = self._require()
        item.content = cipher.encrypt_text(content, item.id) or ""
        item.subject = cipher.encrypt_text(subject, item.id)

    def reveal(self, items: Any) -> list[MemoryItem]:
        """Put plaintext on loaded items (idempotent; not a change SQLAlchemy would flush)."""
        cipher, _ = self._require()
        out = []
        for item in items:
            if not getattr(item, "_jarvis_plain", False) or item.content.startswith("v1:"):
                try:
                    set_committed_value(item, "content", cipher.decrypt_text(item.content, item.id))
                    set_committed_value(item, "subject", cipher.decrypt_text(item.subject, item.id))
                except DecryptError:
                    if not getattr(item, "_jarvis_plain", False):
                        raise
                item._jarvis_plain = True
            out.append(item)
        return out

    async def _index(self, session: AsyncSession, item: MemoryItem, content: str) -> None:
        cipher, _ = self._require()
        await session.execute(text("DELETE FROM memory_fts WHERE item_id = :id"), {"id": item.id})
        await session.execute(
            text("INSERT INTO memory_fts(tokens, item_id) VALUES (:t, :id)"),
            {"t": cipher.index_tokens(content), "id": item.id},
        )

    async def get(self, session: AsyncSession, workspace_id: str, item_id: str) -> MemoryItem | None:
        item = await MemoryRepository(session, workspace_id).get(item_id)
        return self.reveal([item])[0] if item else None

    async def list_items(
        self, session: AsyncSession, workspace_id: str, *conditions: Any, **kw: Any
    ) -> list[MemoryItem]:
        return self.reveal(await MemoryRepository(session, workspace_id).list(*conditions, **kw))

    # ------------------------------------------------------------ status

    @property
    def _identical(self) -> float:
        return self.embedder.thresholds.identical if self.embedder else 1.0

    def status(self) -> dict[str, Any]:
        return {
            "available": self.available,
            "encrypted": True,
            "locked_reason": self.lock_reason,
            "vector_store": self.store.name if self.store else None,
            "embedding_model": self.embedder.name if self.embedder else None,
            "embedder": self.embedder.status() if self.embedder else "off",
        }

    async def _embed_passage(self, content: str) -> np.ndarray | None:
        if self.embedder is None:
            return None
        try:
            vector: np.ndarray = (await self.embedder.embed_passages([content]))[0]
            return vector
        except Exception as exc:  # the item is kept; reindex adds the vector later
            log.warning("embed_failed", error_type=type(exc).__name__)
            return None

    async def _embed_query(self, query: str) -> np.ndarray | None:
        if self.embedder is None:
            return None
        try:
            vector: np.ndarray = (await self.embedder.embed_queries([query]))[0]
            return vector
        except Exception as exc:
            log.warning("embed_failed", error_type=type(exc).__name__)
            return None

    # ------------------------------------------------------------ write

    async def _auto_writes_today(self, session: AsyncSession, workspace_id: str) -> int:
        since = (datetime.now(UTC) - timedelta(days=1)).isoformat().replace("+00:00", "Z")
        count = await session.scalar(
            select(func.count())
            .select_from(MemoryItem)
            .where(
                MemoryItem.workspace_id == workspace_id,
                MemoryItem.source_type == "user_implicit",
                MemoryItem.status == "active",
                MemoryItem.created_at >= since,
            )
        )
        return int(count or 0)

    async def _similar(
        self, session: AsyncSession, workspace_id: str, vector: np.ndarray | None, candidate: Candidate
    ) -> list[tuple[MemoryItem, float]]:
        """Active or pending items close to the candidate, closest first."""
        _, store = self._require()
        found: dict[str, tuple[MemoryItem, float]] = {}
        if vector is not None and self.embedder is not None:
            for item_id, similarity in await store.search(
                session, workspace_id, self.embedder.name, vector, 5, ("active", "pending_review")
            ):
                if similarity >= self.embedder.thresholds.duplicate:
                    item = await self.get(session, workspace_id, item_id)
                    if item is not None:
                        found[item.id] = (item, similarity)
        else:  # no vectors: catch at least the same text written again
            normalized = _normalized(candidate.content)
            for item in await self.list_items(
                session,
                workspace_id,
                MemoryItem.status.in_(("active", "pending_review")),
                order_by=MemoryItem.created_at.desc(),
                limit=2000,
            ):
                if _normalized(item.content) == normalized:
                    found[item.id] = (item, 1.0)
        return sorted(found.values(), key=lambda pair: -pair[1])

    async def write(
        self,
        session: AsyncSession,
        workspace: Workspace,
        candidate: Candidate,
        source_type: SourceType,
        source_ref: str | None = None,
        *,
        actor: str = "jarvis",
        force_review: bool = False,
    ) -> WriteResult:
        """Run one candidate through the pipeline. Adds to the session; the caller commits."""
        if not self.available:
            return WriteResult("unavailable", detail=self.lock_reason)
        _, store = self._require()
        reason = scan.rejection_reason(candidate.content)
        if reason is not None:
            await audit.append(
                session,
                "memory.rejected",
                actor=actor,
                data={"reason": reason, "source_type": source_type, "workspace_id": workspace.id},
            )
            return WriteResult("rejected_secret" if reason == "secret" else "rejected_client_data")

        vector = await self._embed_passage(candidate.content)
        replaces: MemoryItem | None = None
        conflict = False
        for existing, similarity in await self._similar(session, workspace.id, vector, candidate):
            verdict: extract.Verdict | None = "same" if similarity >= self._identical else None
            if verdict is None and self.registry is not None:
                verdict = await extract.judge(
                    session, self.registry, workspace, existing.content, candidate.content
                )
            if verdict is None:  # no model to judge: the owner's own words win, others are reviewed
                verdict = "refines" if source_type == "user_explicit" else "contradicts"
            if verdict == "same":
                existing.access_count += 1
                existing.confidence = max(existing.confidence, candidate.confidence)
                if source_type == "user_explicit" and existing.status == "pending_review":
                    existing.status = "active"  # the owner confirmed it in their own words
                existing.updated_at = now_iso()
                await audit.append(
                    session,
                    "memory.duplicate",
                    actor=actor,
                    target=existing.id,
                    data={"source_type": source_type},
                )
                return WriteResult("duplicate", existing)
            if verdict in ("refines", "contradicts"):
                replaces = existing
                conflict = verdict == "contradicts"
                break

        status = self._policy(candidate, source_type)
        if force_review or (conflict and source_type != "user_explicit"):
            status = "pending_review"
        if (
            status == "active"
            and source_type == "user_implicit"
            and await self._auto_writes_today(session, workspace.id) >= DAILY_AUTO_LIMIT
        ):
            status = "pending_review"

        now = now_iso()
        item = MemoryItem(
            id=new_id(),
            workspace_id=workspace.id,
            type=candidate.type,
            category=candidate.category,
            kind=candidate.kind,
            content="",
            subject=None,
            confidence=1.0 if source_type == "user_explicit" else candidate.confidence,
            status=status,
            source_type=source_type,
            source_ref=source_ref,
            valid_from=now,
            valid_until=candidate.valid_until,
            importance=candidate.importance,
            supersedes_id=replaces.id if replaces else None,
            embedding_model=self.embedder.name if vector is not None and self.embedder else None,
            created_at=now,
            updated_at=now,
        )
        self._seal(item, candidate.content, candidate.subject)
        MemoryRepository(session, workspace.id).add(item)
        await session.flush()
        set_committed_value(item, "content", candidate.content)
        set_committed_value(item, "subject", candidate.subject)
        item._jarvis_plain = True  # type: ignore[attr-defined]
        await self._index(session, item, candidate.content)
        if vector is not None and self.embedder is not None:
            await store.upsert(session, item.id, self.embedder.name, vector)
        if replaces is not None and status == "active":
            replaces.status = "superseded"
            replaces.updated_at = now
        await audit.append(
            session,
            "memory.write",
            actor=actor,
            target=item.id,
            level=1,
            data={
                "status": status,
                "source_type": source_type,
                "kind": item.kind,
                "workspace_id": workspace.id,
                "supersedes": replaces.id if replaces else None,
                "conflict": conflict,
            },
        )
        action: Action = "pending_review" if status == "pending_review" else "created"
        if replaces is not None and status == "active":
            action = "superseded"
        return WriteResult(action, item, replaced_id=replaces.id if replaces else None)

    @staticmethod
    def _policy(candidate: Candidate, source_type: SourceType) -> str:
        if source_type in ("user_explicit", "task_result"):
            return "active"
        if source_type in ("web", "document"):
            return "pending_review"
        return "active" if candidate.confidence >= IMPLICIT_ACTIVE_CONFIDENCE else "pending_review"

    # ------------------------------------------------------------ automatic extraction

    async def learn_from_message(
        self,
        session: AsyncSession,
        workspace: Workspace,
        message_id: str,
        message_text: str,
        cg1_masked: bool,
    ) -> list[WriteResult]:
        """After a reply: what in the owner's message is worth remembering (best effort, never raises).

        Never in a workspace marked as holding client data, and never for a message that carried
        client identifiers (CG-1): only the owner's explicit "remember" writes there (D-15)."""
        if cg1_masked or workspace.contains_client_pii or self.registry is None or not self.available:
            return []
        if extract.explicit_request(message_text) is not None:
            return []  # written before the reply (ChatRunner), so the reply could confirm it
        if commands.is_command(message_text):
            return []  # "forget / outdated / what do you remember" is about memory, not new knowledge
        results: list[WriteResult] = []
        try:
            for candidate in await extract.extract_candidates(
                session, self.registry, workspace, message_text
            ):
                results.append(await self.write(session, workspace, candidate, "user_implicit", message_id))
            await session.commit()
        except Exception as exc:
            await session.rollback()
            log.warning("memory_learn_failed", error_type=type(exc).__name__)
            return []
        return results

    # ------------------------------------------------------------ retrieval

    async def _fts(
        self, session: AsyncSession, workspace_id: str, query: str, statuses: tuple[str, ...]
    ) -> dict[str, float]:
        cipher, _ = self._require()
        tokens = cipher.query_tokens(query_words(query))
        if not tokens:
            return {}
        match = " OR ".join(tokens)  # hex tokens: nothing to quote or escape
        statement = text(
            "SELECT f.item_id, bm25(memory_fts) AS rank FROM memory_fts f "
            "JOIN memory_items m ON m.id = f.item_id "
            "WHERE memory_fts MATCH :q AND m.workspace_id = :ws AND m.status IN :statuses "
            "AND (m.valid_until IS NULL OR m.valid_until > :now) ORDER BY rank LIMIT :k"
        ).bindparams(bindparam("statuses", expanding=True))
        rows = await session.execute(
            statement,
            {
                "q": match,
                "ws": workspace_id,
                "now": now_iso(),
                "k": CANDIDATES_PER_SOURCE,
                "statuses": list(statuses),
            },
        )
        return {item_id: float(rank) for item_id, rank in rows.all()}

    async def search(
        self,
        session: AsyncSession,
        workspace_id: str,
        query: str,
        *,
        limit: int = 8,
        budget_tokens: int = DEFAULT_BUDGET_TOKENS,
        touch: bool = True,
        statuses: tuple[str, ...] = ("active",),
    ) -> list[Hit]:
        """Relevant items of one workspace (only ``active`` ones unless told otherwise)."""
        if not workspace_id:
            raise ValueError("workspace_id is required")
        if not self.available:
            return []
        _, store = self._require()
        bm25 = await self._fts(session, workspace_id, query, statuses)
        similarity: dict[str, float] = {}
        query_vector = await self._embed_query(query)
        if query_vector is not None and self.embedder is not None:
            for item_id, sim in await store.search(
                session, workspace_id, self.embedder.name, query_vector, CANDIDATES_PER_SOURCE, statuses
            ):
                similarity[item_id] = sim
        if similarity:
            best = max(similarity.values())
            limits = self.embedder.thresholds  # type: ignore[union-attr]  # similarity implies an embedder
            cutoff = max(limits.relevant_floor, best - limits.relevant_margin)
            relevant = {i for i, s in similarity.items() if s >= cutoff}
            relevant |= {i for i in bm25 if similarity.get(i, 0.0) >= limits.fts_min}
        else:  # no embedder (or no vectors yet): full-text only
            relevant = set(bm25)
        if not relevant:
            return []
        items = {
            i.id: i
            for i in await self.list_items(
                session, workspace_id, MemoryItem.id.in_(relevant), MemoryItem.status.in_(statuses)
            )
        }
        embeddings = await store.vectors_of(session, list(items))
        best_bm25 = min(bm25.values()) if bm25 else 0.0  # bm25() is negative: lower is better
        floor = self.embedder.thresholds.score_floor if self.embedder else 0.0
        now = datetime.now(UTC)
        hits: list[Hit] = []
        for item_id, item in items.items():
            item_sim = similarity.get(item_id)
            vec_score = 0.0 if item_sim is None else min(1.0, max(0.0, (item_sim - floor) / (1 - floor)))
            raw_bm25 = bm25.get(item_id)
            bm25_score = raw_bm25 / best_bm25 if raw_bm25 is not None and best_bm25 < 0 else 0.0
            age_days = max(0.0, (now - parse_iso(item.updated_at)).total_seconds() / 86400)
            recency = math.exp(-age_days * math.log(2) / RECENCY_HALF_LIFE_DAYS)
            importance = (item.importance - 1) / 4
            access = min(1.0, math.log1p(item.access_count) / math.log(20))
            score = (
                WEIGHTS["vec"] * vec_score
                + WEIGHTS["bm25"] * bm25_score
                + WEIGHTS["recency"] * recency
                + WEIGHTS["importance"] * importance
                + WEIGHTS["access"] * access
            )
            hits.append(Hit(item, score, item_sim, raw_bm25, embeddings.get(item_id)))
        picked = self._mmr(hits, limit, budget_tokens)
        if touch and picked:
            stamp = now_iso()
            for hit in picked:
                hit.item.access_count += 1
                hit.item.last_accessed_at = stamp
        return picked

    @staticmethod
    def _mmr(hits: list[Hit], limit: int, budget_tokens: int) -> list[Hit]:
        """Maximal marginal relevance: skip near-repeats of what is already picked."""
        remaining = sorted(hits, key=lambda h: -h.score)
        picked: list[Hit] = []
        used = 0
        while remaining and len(picked) < limit:

            def mmr_value(hit: Hit) -> float:
                if hit.vector is None or not picked:
                    return hit.score
                overlap = (
                    max(float(hit.vector @ p.vector) for p in picked if p.vector is not None)
                    if any(p.vector is not None for p in picked)
                    else 0.0
                )
                return MMR_LAMBDA * hit.score - (1 - MMR_LAMBDA) * overlap

            best = max(remaining, key=mmr_value)
            remaining.remove(best)
            cost = estimate_tokens(best.item.content) + 12
            if used + cost > budget_tokens:
                continue
            used += cost
            picked.append(best)
        return picked

    # ------------------------------------------------------------ re-index

    async def reindex(self, session: AsyncSession, batch: int = 64) -> int:
        """Embed items that have no vector from the current model (new model, or written while
        the embedder was unavailable). Returns how many were embedded."""
        if self.embedder is None or not self.available:
            return 0
        _, store = self._require()
        done = 0
        while True:
            items = (
                await session.scalars(
                    select(MemoryItem)
                    .where(
                        MemoryItem.status != "deleted",
                        (MemoryItem.embedding_model.is_(None))
                        | (MemoryItem.embedding_model != self.embedder.name),
                    )
                    .limit(batch)
                )
            ).all()
            if not items:
                return done
            self.reveal(items)
            vectors_ = await self.embedder.embed_passages([i.content for i in items])
            for item, vector in zip(items, vectors_, strict=True):
                await store.upsert(session, item.id, self.embedder.name, vector)
                item.embedding_model = self.embedder.name
            await session.commit()
            done += len(items)
