"""ScopedRepository: every query on a workspace-scoped table carries workspace_id.

There is deliberately no default workspace and no unscoped query method; a row
from another workspace is indistinguishable from a missing one.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any, Generic, TypeVar, cast

from sqlalchemy import Select, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Conversation, FeedbackEvent, MemoryItem, Project, Task, Upload

ModelT = TypeVar("ModelT", Project, Task, Conversation, Upload, FeedbackEvent, MemoryItem)


class ScopedRepository(Generic[ModelT]):
    model: type[ModelT]

    def __init__(self, session: AsyncSession, workspace_id: str) -> None:
        if not workspace_id:
            raise ValueError("workspace_id is required")
        self.session = session
        self.workspace_id = workspace_id

    def query(self) -> Select[Any]:
        return select(self.model).where(self.model.workspace_id == self.workspace_id)

    async def get(self, item_id: str) -> ModelT | None:
        return cast("ModelT | None", await self.session.scalar(self.query().where(self.model.id == item_id)))

    async def list(
        self, *conditions: Any, order_by: Any = None, limit: int | None = None
    ) -> Sequence[ModelT]:
        statement = self.query().where(*conditions)
        if order_by is not None:
            statement = (
                statement.order_by(*order_by) if isinstance(order_by, tuple) else statement.order_by(order_by)
            )
        if limit is not None:
            statement = statement.limit(limit)
        return (await self.session.scalars(statement)).all()

    def add(self, item: ModelT) -> ModelT:
        if item.workspace_id != self.workspace_id:
            raise ValueError("item belongs to another workspace")
        self.session.add(item)
        return item

    async def delete(self, item: ModelT) -> None:
        if item.workspace_id != self.workspace_id:
            raise ValueError("item belongs to another workspace")
        await self.session.delete(item)


class ProjectRepository(ScopedRepository[Project]):
    model = Project


class TaskRepository(ScopedRepository[Task]):
    model = Task


class ConversationRepository(ScopedRepository[Conversation]):
    model = Conversation


class UploadRepository(ScopedRepository[Upload]):
    model = Upload


class FeedbackRepository(ScopedRepository[FeedbackEvent]):
    model = FeedbackEvent


class MemoryRepository(ScopedRepository[MemoryItem]):
    model = MemoryItem


SCOPED_REPOSITORIES: tuple[type[ScopedRepository[Any]], ...] = (
    ProjectRepository,
    TaskRepository,
    ConversationRepository,
    UploadRepository,
    FeedbackRepository,
    MemoryRepository,
)
