"""Production timeline (NLE) + assets."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Optional
from uuid import uuid4

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.config import get_settings
from app.models import Asset, AssetVersion, Timeline, TimelineClip, TimelineTrack, User
from app.services.events import EventBus
from app.services.project_service import ProjectService


DEFAULT_TRACKS = [
    ("VIDEO", "Video"),
    ("DIALOGUE", "Dialogue"),
    ("NARRATION", "Narration"),
    ("MUSIC", "Music"),
    ("SFX", "SFX"),
    ("SUBTITLE", "Subtitles"),
]


class AssetService:
    def __init__(self, db: AsyncSession):
        self.db = db
        self.projects = ProjectService(db)
        self.events = EventBus(db)
        self.settings = get_settings()

    async def create_from_bytes(
        self,
        owner: User,
        project_id: str,
        *,
        asset_type: str,
        data: bytes,
        mime_type: str,
        prompt: Optional[str] = None,
        provider: str = "local",
        metadata: Optional[dict] = None,
        width: Optional[int] = None,
        height: Optional[int] = None,
        duration_sec: Optional[float] = None,
    ) -> Asset:
        await self.projects.get_owned(owner, project_id)
        key = f"{project_id}/{asset_type.lower()}/{uuid4()}"
        url = self._store(key, data, mime_type)
        asset = Asset(
            project_id=project_id,
            type=asset_type,
            storage_key=key,
            provider=provider,
            mime_type=mime_type,
            size_bytes=len(data),
            width=width,
            height=height,
            duration_sec=duration_sec,
            prompt=prompt,
            url=url,
            metadata_json=metadata or {},
        )
        self.db.add(asset)
        await self.db.commit()
        await self.db.refresh(asset)
        # Browser-reachable URL (file:// cannot be displayed in the web app)
        asset.url = f"{self.settings.api_public_base_url.rstrip('/')}/api/v1/assets/{asset.id}/file"
        await self.db.commit()
        await self.db.refresh(asset)
        self.db.add(
            AssetVersion(
                asset_id=asset.id,
                version=1,
                storage_key=key,
                url=asset.url,
                prompt=prompt,
                metadata_json=metadata or {},
            )
        )
        await self.db.commit()
        await self.events.emit("ASSET_CREATED", project_id=project_id, payload={"asset_id": asset.id, "type": asset_type})
        return asset

    async def get(self, owner: User, asset_id: str) -> Asset:
        result = await self.db.execute(select(Asset).where(Asset.id == asset_id))
        asset = result.scalar_one_or_none()
        if not asset:
            raise HTTPException(status_code=404, detail="Asset not found")
        await self.projects.get_owned(owner, asset.project_id)
        return asset

    async def list(self, owner: User, project_id: str, asset_type: Optional[str] = None) -> list[Asset]:
        await self.projects.get_owned(owner, project_id)
        q = select(Asset).where(Asset.project_id == project_id).order_by(Asset.created_at.desc())
        if asset_type:
            q = q.where(Asset.type == asset_type)
        result = await self.db.execute(q)
        assets = list(result.scalars().all())
        base = self.settings.api_public_base_url.rstrip("/")
        for a in assets:
            if not a.url or a.url.startswith("file:"):
                a.url = f"{base}/api/v1/assets/{a.id}/file"
        return assets

    def absolute_path(self, asset: Asset) -> Path:
        return Path(self.settings.local_storage_path) / asset.storage_key

    def _store(self, key: str, data: bytes, mime_type: str) -> str:
        root = Path(self.settings.local_storage_path)
        path = root / key
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        return f"file://{path}"


class TimelineService:
    def __init__(self, db: AsyncSession):
        self.db = db
        self.projects = ProjectService(db)
        self.events = EventBus(db)

    async def get_or_create(self, owner: User, project_id: str) -> Timeline:
        await self.projects.get_owned(owner, project_id)
        result = await self.db.execute(
            select(Timeline)
            .where(Timeline.project_id == project_id)
            .options(selectinload(Timeline.tracks).selectinload(TimelineTrack.clips))
            .order_by(Timeline.created_at.asc())
            .limit(1)
        )
        timeline = result.scalar_one_or_none()
        if timeline:
            return timeline
        timeline = Timeline(project_id=project_id, name="Main Timeline")
        self.db.add(timeline)
        await self.db.flush()
        for i, (track_type, name) in enumerate(DEFAULT_TRACKS):
            self.db.add(
                TimelineTrack(timeline_id=timeline.id, track_type=track_type, name=name, sort_order=i)
            )
        await self.db.commit()
        return await self.get_or_create(owner, project_id)

    async def add_clip(self, owner: User, project_id: str, track_id: str, data: dict[str, Any]) -> TimelineClip:
        timeline = await self.get_or_create(owner, project_id)
        track = next((t for t in timeline.tracks if t.id == track_id), None)
        if not track:
            raise HTTPException(status_code=404, detail="Track not found")
        clip = TimelineClip(track_id=track_id, **_clip_fields(data))
        self.db.add(clip)
        await self.db.commit()
        await self.db.refresh(clip)
        await self.events.emit("TIMELINE_UPDATED", project_id=project_id, payload={"clip_id": clip.id})
        return clip

    async def update_clip(
        self, owner: User, project_id: str, clip_id: str, data: dict[str, Any]
    ) -> TimelineClip:
        await self.projects.get_owned(owner, project_id)
        result = await self.db.execute(select(TimelineClip).where(TimelineClip.id == clip_id))
        clip = result.scalar_one_or_none()
        if not clip:
            raise HTTPException(status_code=404, detail="Clip not found")
        for key, value in _clip_fields(data).items():
            setattr(clip, key, value)
        await self.db.commit()
        await self.db.refresh(clip)
        await self.events.emit("TIMELINE_UPDATED", project_id=project_id, payload={"clip_id": clip.id})
        return clip

    async def delete_clip(self, owner: User, project_id: str, clip_id: str) -> None:
        await self.projects.get_owned(owner, project_id)
        result = await self.db.execute(select(TimelineClip).where(TimelineClip.id == clip_id))
        clip = result.scalar_one_or_none()
        if not clip:
            raise HTTPException(status_code=404, detail="Clip not found")
        await self.db.delete(clip)
        await self.db.commit()
        await self.events.emit("TIMELINE_UPDATED", project_id=project_id, payload={"deleted_clip_id": clip_id})


def _clip_fields(data: dict[str, Any]) -> dict[str, Any]:
    allowed = {
        "asset_id",
        "shot_id",
        "label",
        "start_sec",
        "end_sec",
        "source_start_sec",
        "source_end_sec",
        "volume",
        "transform",
        "effects",
        "transition_in",
        "transition_out",
        "sort_order",
    }
    return {k: v for k, v in data.items() if k in allowed}
