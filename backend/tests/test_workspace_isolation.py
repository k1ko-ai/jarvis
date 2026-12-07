"""Cross-workspace leak tests: every scoped repository and every scoped endpoint."""

from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.core.clock import new_id, now_iso
from app.db.engine import create_engine, create_sessionmaker, upgrade_database
from app.db.models import (
    AgentProfile,
    Conversation,
    FeedbackEvent,
    MemoryItem,
    Project,
    Task,
    Upload,
    Workspace,
)
from app.repositories.scoped import SCOPED_REPOSITORIES, ScopedRepository
from tests.conftest import Device, ws_headers


def _row(model: type[Any], workspace_id: str) -> Any:
    now = now_iso()
    if model is Project:
        return Project(
            id=new_id(),
            workspace_id=workspace_id,
            name=f"p-{new_id()}",
            description=None,
            status="active",
            created_at=now,
        )
    if model is Conversation:
        return Conversation(id=new_id(), workspace_id=workspace_id, created_at=now, updated_at=now)
    if model is Upload:
        return Upload(
            id=new_id(),
            workspace_id=workspace_id,
            name="synthetic.txt",
            mime="text/plain",
            size=1,
            sha256="0" * 64,
            created_at=now,
            expires_at=now,
        )
    if model is FeedbackEvent:
        return FeedbackEvent(
            id=new_id(),
            workspace_id=workspace_id,
            kind="thumbs_up",
            message_id=None,
            conversation_id=None,
            content=None,
            agent_id=None,
            provider_id=None,
            model=None,
            model_role=None,
            created_at=now,
        )
    if model is MemoryItem:
        return MemoryItem(
            id=new_id(),
            workspace_id=workspace_id,
            content="Synthetic fact",
            status="active",
            source_type="user_explicit",
            created_at=now,
            updated_at=now,
        )
    return Task(
        id=new_id(),
        workspace_id=workspace_id,
        project_id=None,
        title="t",
        description=None,
        status="inbox",
        priority="normal",
        deadline=None,
        assigned_agent="owner",
        follow_up=None,
        follow_up_at=None,
        origin="manual",
        created_at=now,
        updated_at=now,
        started_at=None,
        completed_at=None,
        status_reason=None,
    )


@pytest.mark.parametrize("repo_cls", SCOPED_REPOSITORIES, ids=lambda c: c.__name__)
async def test_repository_never_returns_other_workspace_rows(
    tmp_path, repo_cls: type[ScopedRepository[Any]]
) -> None:  # type: ignore[no-untyped-def]
    db = tmp_path / "iso.db"
    upgrade_database(db)
    engine = create_engine(db)
    maker = create_sessionmaker(engine)
    async with maker() as session:
        a, b = new_id(), new_id()
        for ws_id, name in ((a, "A"), (b, "B")):
            session.add(
                Workspace(
                    id=ws_id,
                    name=name,
                    kind="company",
                    color="#000000",
                    language="ru",
                    currency="UZS",
                    contains_client_pii=0,
                    archived=0,
                    created_at=now_iso(),
                )
            )
        session.add(
            AgentProfile(
                id="personal_assistant",
                display_name="PA",
                instructions_md="-",
                model_role="main",
                allowed_tools_json="[]",
                available_from_phase=2,
                updated_at=now_iso(),
            )
        )
        await session.flush()
        row_b = _row(repo_cls.model, b)
        session.add(row_b)
        await session.commit()

        repo_a = repo_cls(session, a)
        assert await repo_a.get(row_b.id) is None
        assert list(await repo_a.list()) == []
        with pytest.raises(ValueError):
            repo_a.add(_row(repo_cls.model, b))
        with pytest.raises(ValueError):
            await repo_a.delete(row_b)
        assert [r.id for r in await repo_cls(session, b).list()] == [row_b.id]
    await engine.dispose()


@pytest.mark.parametrize("repo_cls", SCOPED_REPOSITORIES, ids=lambda c: c.__name__)
def test_repository_requires_workspace(repo_cls: type[ScopedRepository[Any]]) -> None:
    with pytest.raises(ValueError):
        repo_cls(None, "")  # type: ignore[arg-type]


@pytest.mark.parametrize("resource", ["tasks", "projects"])
def test_api_does_not_leak_between_workspaces(
    client: TestClient, owner: Device, personal_ws: str, resource: str
) -> None:
    other = client.post("/api/v1/workspaces", json={"name": "Company"}, headers=owner.headers).json()["id"]
    body = {"title": "secret plan"} if resource == "tasks" else {"name": "secret project"}
    created = client.post(f"/api/v1/{resource}", json=body, headers=ws_headers(owner, other)).json()
    mine = ws_headers(owner, personal_ws)

    assert client.get(f"/api/v1/{resource}", headers=mine).json()["items"] == []
    assert client.patch(f"/api/v1/{resource}/{created['id']}", json={}, headers=mine).status_code == 404
    assert client.delete(f"/api/v1/{resource}/{created['id']}", headers=mine).status_code == 404
    if resource == "tasks":
        assert client.get(f"/api/v1/tasks/{created['id']}", headers=mine).status_code == 404
        for view in ("today", "overdue", "waiting", "blocked", "upcoming"):
            assert client.get(f"/api/v1/tasks?view={view}", headers=mine).json()["items"] == []
