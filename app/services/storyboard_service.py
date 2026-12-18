"""Storyboard: generate stills from locked character canon, pick one, place on timeline."""

from __future__ import annotations

from typing import Any, Optional

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.models import (
    Character,
    CharacterReference,
    Location,
    Scene,
    Shot,
    ShotFrame,
    Story,
    TimelineClip,
    User,
)
from app.providers.registry import get_providers
from app.services.canon_service import apply_visual_bible
from app.services.cost_service import CostService
from app.services.events import EventBus
from app.services.project_service import ProjectService
from app.services.story_service import CharacterService, ScreenplayService, StoryService
from app.services.timeline_service import AssetService, TimelineService

VARIANT_NOTES = (
    "wider establishing composition, more environment",
    "tighter coverage on the character, cinematic close framing",
    "alternate lighting and camera height",
    "over-the-shoulder coverage",
    "insert detail / texture beat",
    "silhouette / backlight variant",
)


class StoryboardService:
    def __init__(self, db: AsyncSession):
        self.db = db
        self.projects = ProjectService(db)
        self.events = EventBus(db)
        self.screenplay = ScreenplayService(db)
        self.story = StoryService(db)
        self.characters = CharacterService(db)
        self.assets = AssetService(db)
        self.timeline = TimelineService(db)
        self.cost = CostService(db)
        self.settings = get_settings()
        self.providers = get_providers()

    async def get_shot(self, owner: User, project_id: str, shot_id: str) -> Shot:
        await self.projects.get_owned(owner, project_id)
        result = await self.db.execute(
            select(Shot).where(Shot.id == shot_id, Shot.project_id == project_id)
        )
        shot = result.scalar_one_or_none()
        if not shot:
            raise HTTPException(status_code=404, detail="Shot not found")
        return shot

    async def list_frames(self, shot_id: str) -> list[ShotFrame]:
        result = await self.db.execute(
            select(ShotFrame).where(ShotFrame.shot_id == shot_id).order_by(ShotFrame.created_at.asc())
        )
        return list(result.scalars().all())

    async def bootstrap(self, owner: User, project_id: str) -> list[Shot]:
        """Ensure the project has at least one scene + shot to storyboard."""
        scenes = await self.screenplay.list_scenes(owner, project_id)
        shots = await self.screenplay.list_shots(owner, project_id)
        if scenes and shots:
            return shots
        story = await self.story.get_or_create_main_story(owner, project_id)
        chars = await self.characters.list(owner, project_id)
        if not scenes:
            scene = await self.screenplay.create_scene(
                owner,
                project_id,
                {
                    "title": "Opening",
                    "number": 1,
                    "description": story.logline or story.premise or story.title,
                    "visual_direction": story.tone or "cinematic",
                    "character_ids": [c.id for c in chars[:3]],
                    "time_of_day": "NIGHT",
                },
            )
        else:
            scene = scenes[0]
        if not shots:
            lead = chars[0] if chars else None
            await self.screenplay.create_shot(
                owner,
                project_id,
                {
                    "title": "Opening shot",
                    "scene_id": scene.id,
                    "number": 1,
                    "shot_size": "WIDE",
                    "camera_movement": "SLOW_PUSH",
                    "duration_sec": 6,
                    "mood": story.tone,
                    "visual_prompt": self._opening_prompt(story, lead),
                    "sort_order": 0,
                },
            )
        return await self.screenplay.list_shots(owner, project_id)

    async def generate_frames(
        self,
        owner: User,
        project_id: str,
        shot_id: str,
        *,
        count: int = 3,
        confirm: bool = False,
        prompt: Optional[str] = None,
    ) -> Shot:
        shot = await self.get_shot(owner, project_id, shot_id)
        base = await self.build_prompt(owner, project_id, shot, extra=prompt)
        n = max(1, min(count, 6))
        await self.cost.charge(
            owner,
            credits=self.settings.image_credit_cost * n,
            operation="generate_storyboard_frames",
            provider=self.providers.image.name,
            project_id=project_id,
            confirm_expensive=confirm,
        )
        existing = await self.list_frames(shot_id)
        for i in range(n):
            note = VARIANT_NOTES[i % len(VARIANT_NOTES)]
            variant = f"{base} — look option {i + 1}: {note}"
            img = self.providers.image.generate_image(variant, width=1280, height=720)
            asset = await self.assets.create_from_bytes(
                owner,
                project_id,
                asset_type="IMAGE",
                data=img.data,
                mime_type=img.mime_type,
                prompt=variant,
                provider=self.providers.image.name,
                width=img.width,
                height=img.height,
                metadata={"shot_id": shot.id, "look_index": i + 1},
            )
            frame = ShotFrame(
                shot_id=shot.id,
                asset_id=asset.id,
                url=asset.url,
                prompt=variant,
                label=f"option-{len(existing) + i + 1}",
                source="generate",
                is_selected=False,
                version=len(existing) + i + 1,
            )
            self.db.add(frame)
            await self.db.commit()
        frames = await self.list_frames(shot_id)
        if frames and not any(f.is_selected for f in frames):
            await self.select_frame(owner, project_id, shot_id, frames[0].id)
        return await self.get_shot(owner, project_id, shot_id)

    async def select_frame(self, owner: User, project_id: str, shot_id: str, frame_id: str) -> Shot:
        shot = await self.get_shot(owner, project_id, shot_id)
        result = await self.db.execute(
            select(ShotFrame).where(ShotFrame.id == frame_id, ShotFrame.shot_id == shot_id)
        )
        chosen = result.scalar_one_or_none()
        if not chosen:
            raise HTTPException(status_code=404, detail="Frame not found")
        others = await self.list_frames(shot_id)
        for frame in others:
            frame.is_selected = frame.id == frame_id
            if frame.is_selected:
                frame.label = "selected"
            elif frame.label == "selected":
                frame.label = "option"
        shot.asset_id = chosen.asset_id
        if chosen.prompt:
            shot.visual_prompt = chosen.prompt
        await self.db.commit()
        await self.events.emit(
            "SHOT_FRAME_SELECTED",
            project_id=project_id,
            payload={"shot_id": shot_id, "frame_id": frame_id, "asset_id": chosen.asset_id},
        )
        from app.rag.service import RagService

        await RagService(self.db).ingest(
            project_id=project_id,
            content=f"Canon storyboard frame locked for shot {shot.title or shot_id}: {chosen.prompt or chosen.label}",
            asset_type="scene",
            memory_status="CANON",
            metadata={"shot_id": shot_id, "frame_id": frame_id, "status": "CANON"},
        )
        return await self.get_shot(owner, project_id, shot_id)

    async def place_on_timeline(
        self, owner: User, project_id: str, shot_id: str
    ) -> dict[str, Any]:
        shot = await self.get_shot(owner, project_id, shot_id)
        frames = await self.list_frames(shot_id)
        selected = next((f for f in frames if f.is_selected), frames[-1] if frames else None)
        if not selected or not selected.asset_id:
            raise HTTPException(status_code=400, detail="Select a storyboard frame first")
        timeline = await self.timeline.get_or_create(owner, project_id)
        video_track = next((t for t in timeline.tracks if t.track_type == "VIDEO"), None)
        if not video_track:
            raise HTTPException(status_code=400, detail="No video track on timeline")
        last_end = 0.0
        for clip in video_track.clips:
            last_end = max(last_end, clip.end_sec or 0)
        duration = shot.duration_sec or 6.0
        clip = await self.timeline.add_clip(
            owner,
            project_id,
            video_track.id,
            {
                "asset_id": selected.asset_id,
                "shot_id": shot.id,
                "label": shot.title or selected.label or "Shot",
                "start_sec": last_end,
                "end_sec": last_end + duration,
                "source_start_sec": 0,
                "source_end_sec": duration,
            },
        )
        return {
            "clip_id": clip.id,
            "timeline_id": timeline.id,
            "track_id": video_track.id,
            "start_sec": clip.start_sec,
            "end_sec": clip.end_sec,
            "label": clip.label,
        }

    async def build_prompt(
        self, owner: User, project_id: str, shot: Shot, extra: Optional[str] = None
    ) -> str:
        story_result = await self.db.execute(
            select(Story).where(Story.project_id == project_id, Story.is_main.is_(True)).limit(1)
        )
        story = story_result.scalar_one_or_none()
        scene: Scene | None = None
        location: Location | None = None
        if shot.scene_id:
            scene_result = await self.db.execute(select(Scene).where(Scene.id == shot.scene_id))
            scene = scene_result.scalar_one_or_none()
            if scene and scene.location_id:
                loc_result = await self.db.execute(select(Location).where(Location.id == scene.location_id))
                location = loc_result.scalar_one_or_none()

        char_ids: list[str] = []
        if scene and scene.character_ids:
            char_ids = list(scene.character_ids)
        if not char_ids:
            chars = await self.characters.list(owner, project_id)
            char_ids = [c.id for c in chars[:2]]

        canon_bits: list[str] = []
        if char_ids:
            char_result = await self.db.execute(select(Character).where(Character.id.in_(char_ids)))
            characters = list(char_result.scalars().all())
            ref_result = await self.db.execute(
                select(CharacterReference).where(
                    CharacterReference.character_id.in_(char_ids),
                    CharacterReference.is_selected.is_(True),
                )
            )
            selected_refs = {r.character_id: r for r in ref_result.scalars().all()}
            for c in characters:
                look = selected_refs.get(c.id)
                bits = [f"character {c.name}"]
                if c.age:
                    bits.append(f"age {c.age}")
                if c.appearance:
                    bits.append(c.appearance)
                if c.clothing:
                    bits.append(c.clothing)
                if look and look.prompt:
                    bits.append(f"locked look: {look.prompt[:220]}")
                elif look and look.url:
                    bits.append("use the previously selected character reference look")
                canon_bits.append(", ".join(bits))

        parts = [
            extra,
            shot.visual_prompt,
            shot.description,
            f"{shot.shot_size.replace('_', ' ').lower()} shot",
            f"{shot.camera_movement.replace('_', ' ').lower()} camera",
            shot.lighting,
            shot.mood,
            shot.lens,
            scene.title if scene else None,
            scene.description if scene else None,
            scene.visual_direction if scene else None,
            scene.time_of_day and f"time of day {scene.time_of_day}" if scene else None,
            location and f"location {location.name}: {location.description or location.visual_style or ''}",
            story.tone if story else None,
            story.logline if story else None,
            *canon_bits,
            "cinematic film still, consistent character identity, production storyboard frame",
        ]
        assembled = ", ".join(p for p in parts if p)
        project = await self.projects.get_owned(owner, project_id)
        return apply_visual_bible(assembled, project.style_profile)

    def _opening_prompt(self, story: Story, lead: Character | None) -> str:
        bits = [
            story.logline or story.premise or story.title,
            story.tone,
            lead and f"featuring {lead.name}",
            lead and lead.appearance,
        ]
        return ", ".join(p for p in bits if p)
