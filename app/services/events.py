"""Domain event bus — persist + optional side effects (indexing hooks)."""

from __future__ import annotations

from typing import Any, Optional

from sqlalchemy.ext.asyncio import AsyncSession

from app.models import DomainEvent


class EventBus:
    def __init__(self, db: AsyncSession):
        self.db = db

    async def emit(
        self,
        event_type: str,
        *,
        project_id: Optional[str] = None,
        payload: Optional[dict[str, Any]] = None,
    ) -> DomainEvent:
        event = DomainEvent(event_type=event_type, project_id=project_id, payload=payload or {})
        self.db.add(event)
        await self.db.commit()
        await self.db.refresh(event)
        return event
