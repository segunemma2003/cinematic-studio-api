"""Publishing + social clip helpers (provider-independent)."""

from __future__ import annotations

from typing import Any, Optional

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Publication, User
from app.providers.registry import get_providers
from app.services.events import EventBus
from app.services.project_service import ProjectService


class PublishingService:
    def __init__(self, db: AsyncSession):
        self.db = db
        self.projects = ProjectService(db)
        self.events = EventBus(db)
        self.providers = get_providers()

    async def create_draft(
        self,
        owner: User,
        project_id: str,
        *,
        platform: str,
        title: str,
        description: str = "",
        hashtags: Optional[list[str]] = None,
        asset_id: Optional[str] = None,
        thumbnail_url: Optional[str] = None,
    ) -> Publication:
        await self.projects.get_owned(owner, project_id)
        pub = Publication(
            project_id=project_id,
            platform=platform.upper(),
            status="DRAFT",
            title=title,
            description=description,
            hashtags=hashtags or [],
            asset_id=asset_id,
            thumbnail_url=thumbnail_url,
        )
        self.db.add(pub)
        await self.db.commit()
        await self.db.refresh(pub)
        return pub

    async def publish(self, owner: User, project_id: str, publication_id: str, media_uri: str) -> Publication:
        await self.projects.get_owned(owner, project_id)
        result = await self.db.execute(
            select(Publication).where(Publication.id == publication_id, Publication.project_id == project_id)
        )
        pub = result.scalar_one_or_none()
        if not pub:
            raise HTTPException(status_code=404, detail="Publication not found")
        pub.status = "PUBLISHING"
        await self.db.commit()
        try:
            provider = self.providers.publisher(pub.platform)
            out = provider.publish(
                title=pub.title or "Untitled",
                description=pub.description or "",
                media_uri=media_uri,
                hashtags=pub.hashtags or [],
                thumbnail_uri=pub.thumbnail_url,
            )
            pub.status = out.get("status", "PUBLISHED")
            pub.external_id = out.get("external_id")
            pub.url = out.get("url")
            from datetime import datetime, timezone

            pub.published_at = datetime.now(timezone.utc)
            await self.db.commit()
            await self.db.refresh(pub)
            await self.events.emit(
                "PUBLICATION_COMPLETED", project_id=project_id, payload={"publication_id": pub.id}
            )
            return pub
        except Exception as exc:
            pub.status = "FAILED"
            pub.error = str(exc)
            await self.db.commit()
            await self.db.refresh(pub)
            raise HTTPException(status_code=502, detail=str(exc))

    async def list(self, owner: User, project_id: str) -> list[Publication]:
        await self.projects.get_owned(owner, project_id)
        result = await self.db.execute(
            select(Publication).where(Publication.project_id == project_id).order_by(Publication.created_at.desc())
        )
        return list(result.scalars().all())

    async def suggest_social_clips(self, owner: User, project_id: str, count: int = 5) -> list[dict[str, Any]]:
        """Mock-friendly social clip suggestions from project context."""
        project = await self.projects.get_owned(owner, project_id)
        clips = []
        for i in range(count):
            clips.append(
                {
                    "index": i + 1,
                    "title": f"{project.title} — Moment {i + 1}",
                    "caption": f"Watch moment {i + 1} from {project.title}",
                    "description": project.logline or project.premise or "",
                    "hashtags": ["#cinematic", "#ai", "#shorts", f"#{project.genre or 'story'}"],
                    "aspect_ratio": "9:16",
                    "start_hint_sec": i * 8,
                    "duration_sec": 15,
                }
            )
        return clips
