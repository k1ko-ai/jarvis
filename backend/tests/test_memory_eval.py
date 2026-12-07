"""Phase 3 acceptance 3: retrieval quality on a fixed 30-question set (top-5 ≥ 80%).

Runs the real pipeline (encrypted write, blind full-text index, local multilingual-e5-small,
relevance gate, MMR) and needs the model files, so it is skipped unless they are cached
(``<repo>/.jarvis-data/models`` or ``JARVIS_EVAL_MODELS``); CI does not download them.
Run: ``python -m pytest tests/test_memory_eval.py -s -o addopts=``.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from app.core.clock import new_id, now_iso
from app.db.engine import create_engine, create_sessionmaker, upgrade_database
from app.db.models import Workspace
from app.memory.crypto import MemoryCipher, new_master_key
from app.memory.embedder import FastEmbedE5
from app.memory.extract import Candidate
from app.memory.service import MemoryService

REPO = Path(__file__).resolve().parents[2]
MODELS = Path(os.environ.get("JARVIS_EVAL_MODELS", REPO / ".jarvis-data" / "models"))
FIXTURE = Path(__file__).parent / "fixtures" / "memory_eval.json"

pytestmark = pytest.mark.skipif(
    not any(MODELS.glob("models--Xenova--multilingual-e5-small*")),
    reason="the embedding model is not cached locally (acceptance 3 runs on the owner's laptop)",
)


async def test_top5_accuracy_on_30_questions(tmp_path: Path) -> None:
    data = json.loads(FIXTURE.read_text(encoding="utf-8"))
    db = tmp_path / "eval.db"
    upgrade_database(db)
    engine = create_engine(db)
    maker = create_sessionmaker(engine)
    service = MemoryService(FastEmbedE5(MODELS), MemoryCipher(new_master_key()))
    workspace = Workspace(
        id=new_id(),
        name="Eval",
        kind="company",
        color="#000000",
        language="ru",
        currency="UZS",
        contains_client_pii=0,
        archived=0,
        created_at=now_iso(),
    )
    ids: dict[str, str] = {}
    async with maker() as session:
        session.add(workspace)
        await session.commit()
        for key, text in data["facts"].items():
            result = await service.write(session, workspace, Candidate(content=text), "user_explicit")
            await session.commit()
            assert result.item is not None and result.action == "created", (key, result.action)
            ids[result.item.id] = key

        top1 = top5 = 0
        misses: list[str] = []
        for case in data["questions"]:
            hits = await service.search(session, workspace.id, case["q"], limit=5, touch=False)
            found = [ids[h.item.id] for h in hits]
            top1 += bool(found) and found[0] == case["fact"]
            top5 += case["fact"] in found
            if case["fact"] not in found:
                misses.append(f"{case['lang']}: {case['q']} → expected {case['fact']}, got {found}")
    await engine.dispose()

    total = len(data["questions"])
    print(
        f"\nmemory eval: top-1 {top1}/{total} ({top1 / total:.0%}), top-5 {top5}/{total} ({top5 / total:.0%})"
    )
    for miss in misses:
        print("  miss", miss)
    assert total == 30
    assert top5 / total >= 0.8, misses
