"""Project Canon + Visual Bible — assembled from existing tables, injected into generation."""

from __future__ import annotations

from typing import Any, Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.config import get_settings
from app.models import (
    Character,
    CharacterReference,
    Location,
    Project,
    Shot,
    ShotFrame,
    Story,
    StoryFact,
    User,
    WorldEntity,
)
from app.rag.service import RagService
from app.services.events import EventBus
from app.services.project_service import ProjectService
from app.services.story_service import StoryService

LOCK_KEYS = ("character", "location", "style", "costume", "color", "camera")

FORMAT_MODE = {
    "ANIMATION": "animation",
    "CARTOON": "cartoon",
    "DOCUMENTARY": "documentary",
    "NARRATED_STORY": "illustration",
    "SHORT_FILM": "cinematic",
    "MOVIE": "cinematic",
    "SOCIAL_VIDEO": "stylized",
    "OTHER": "cinematic",
}


def mode_from_format(fmt: str | None) -> str:
    return FORMAT_MODE.get((fmt or "SHORT_FILM").upper(), "cinematic")


def default_style_profile(fmt: str | None = "SHORT_FILM") -> dict[str, Any]:
    return normalize_style_profile({"mode": mode_from_format(fmt)})


def normalize_style_profile(raw: dict | None, fmt: str | None = None) -> dict[str, Any]:
    src = dict(raw or {})
    locks_in = src.get("locks") if isinstance(src.get("locks"), dict) else {}
    palette = src.get("color_palette") or src.get("palette") or []
    if isinstance(palette, str):
        palette = [p.strip() for p in palette.split(",") if p.strip()]
    profile = {
        "mode": src.get("mode") or mode_from_format(fmt),
        "visual_style": src.get("visual_style") or "",
        "color_palette": list(palette),
        "camera_language": src.get("camera_language") or "",
        "lens": src.get("lens") or "",
        "lighting": src.get("lighting") or "",
        "texture": src.get("texture") or "",
        "architecture": src.get("architecture") or "",
        "costume_direction": src.get("costume_direction") or "",
        "aspect_ratio": src.get("aspect_ratio") or "16:9",
        "locks": {key: bool(locks_in.get(key, False)) for key in LOCK_KEYS},
    }
    return profile


def locks_of(style_profile: dict | None) -> dict[str, bool]:
    return normalize_style_profile(style_profile)["locks"]


def style_prompt_fragment(style_profile: dict | None) -> str:
    p = normalize_style_profile(style_profile)
    bits: list[str] = []
    if p["mode"]:
        bits.append(f"{p['mode']} production style")
    for key, label in (
        ("visual_style", "style"),
        ("camera_language", "camera language"),
        ("lens", "lens"),
        ("lighting", "lighting"),
        ("texture", "texture"),
        ("architecture", "architecture"),
        ("costume_direction", "costume"),
        ("aspect_ratio", "aspect"),
    ):
        val = p.get(key)
        if val:
            bits.append(f"{label} {val}")
    palette = p.get("color_palette") or []
    if palette:
        bits.append("palette " + ", ".join(str(c) for c in palette[:8]))
    return "; ".join(bits)


def apply_visual_bible(prompt: str, style_profile: dict | None) -> str:
    frag = style_prompt_fragment(style_profile)
    base = (prompt or "").strip() or "cinematic still"
    if not frag:
        return base
    if frag.lower() in base.lower():
        return base
    return f"{base}. Visual bible: {frag}"


def _public_url(asset_id: str | None, url: str | None) -> str | None:
    if not asset_id:
        return url
    if not url or str(url).startswith("file:"):
        base = get_settings().api_public_base_url.rstrip("/")
        return f"{base}/api/v1/assets/{asset_id}/file"
    return url


class CanonService:
    def __init__(self, db: AsyncSession):
        self.db = db
        self.projects = ProjectService(db)
        self.story = StoryService(db)
        self.events = EventBus(db)

    async def get_project(self, owner: User, project_id: str) -> Project:
        project = await self.projects.get_owned(owner, project_id)
        normalized = normalize_style_profile(project.style_profile, project.format)
        if project.style_profile != normalized:
            project.style_profile = normalized
            await self.db.commit()
            await self.db.refresh(project)
        return project

    async def snapshot(self, owner: User, project_id: str) -> dict[str, Any]:
        project = await self.get_project(owner, project_id)
        story = await self.story.get_or_create_main_story(owner, project_id)
        facts = await self.story.list_facts(owner, project_id)
        chars_result = await self.db.execute(
            select(Character)
            .where(Character.project_id == project_id)
            .options(selectinload(Character.references))
            .order_by(Character.created_at.asc())
        )
        characters = list(chars_result.scalars().unique().all())
        locs_result = await self.db.execute(
            select(Location).where(Location.project_id == project_id).order_by(Location.created_at.asc())
        )
        locations = list(locs_result.scalars().all())
        world_result = await self.db.execute(
            select(WorldEntity).where(WorldEntity.project_id == project_id).order_by(WorldEntity.created_at.asc())
        )
        world = list(world_result.scalars().all())
        frames_result = await self.db.execute(
            select(ShotFrame, Shot)
            .join(Shot, Shot.id == ShotFrame.shot_id)
            .where(Shot.project_id == project_id, ShotFrame.is_selected.is_(True))
            .order_by(Shot.sort_order.asc(), Shot.number.asc())
        )
        locked_frames = []
        for frame, shot in frames_result.all():
            locked_frames.append(
                {
                    "shot_id": shot.id,
                    "shot_title": shot.title,
                    "frame_id": frame.id,
                    "asset_id": frame.asset_id,
                    "url": _public_url(frame.asset_id, frame.url),
                }
            )

        locked_looks = []
        for c in characters:
            selected = next((r for r in (c.references or []) if r.is_selected), None)
            locked_looks.append(
                {
                    "character_id": c.id,
                    "name": c.name,
                    "age": c.age,
                    "appearance": c.appearance,
                    "clothing": c.clothing,
                    "reference_id": selected.id if selected else None,
                    "asset_id": selected.asset_id if selected else None,
                    "url": _public_url(selected.asset_id, selected.url) if selected else None,
                    "prompt": selected.prompt if selected else None,
                    "locked": bool(selected),
                }
            )

        style = normalize_style_profile(project.style_profile, project.format)
        return {
            "project_id": project.id,
            "story": story,
            "style_profile": style,
            "locks": style["locks"],
            "facts": facts,
            "locked_looks": locked_looks,
            "locations": locations,
            "world": [{"id": w.id, "kind": w.kind, "name": w.name, "description": w.description} for w in world],
            "locked_frames": locked_frames,
            "generation_context": self._format_context(project, story, facts, locked_looks, locations, style),
        }

    async def generation_context(self, owner: User, project_id: str) -> str:
        snap = await self.snapshot(owner, project_id)
        return snap["generation_context"]

    async def style_profile(self, owner: User, project_id: str) -> dict[str, Any]:
        project = await self.get_project(owner, project_id)
        return normalize_style_profile(project.style_profile, project.format)

    async def patch(self, owner: User, project_id: str, data: dict[str, Any]) -> dict[str, Any]:
        project = await self.get_project(owner, project_id)
        if data.get("story"):
            await self.story.update_story(owner, project_id, data["story"])
        style = normalize_style_profile(project.style_profile, project.format)
        if data.get("style_profile"):
            incoming = dict(data["style_profile"])
            incoming_locks = incoming.pop("locks", None)
            merged = {**style, **{k: v for k, v in incoming.items() if v is not None}}
            if isinstance(incoming_locks, dict):
                merged["locks"] = {**style["locks"], **{k: bool(v) for k, v in incoming_locks.items() if k in LOCK_KEYS}}
            style = normalize_style_profile(merged, project.format)
        if data.get("locks"):
            style["locks"] = {
                **style["locks"],
                **{k: bool(v) for k, v in dict(data["locks"]).items() if k in LOCK_KEYS},
            }
            style = normalize_style_profile(style, project.format)
        project.style_profile = style
        await self.db.commit()
        for fact in data.get("facts") or []:
            key = str(fact.get("key") or "").strip()
            value = str(fact.get("value") or "").strip()
            if key and value:
                await self.story.add_fact(
                    owner,
                    project_id,
                    key=key,
                    value=value,
                    status="CANON",
                    category=fact.get("category"),
                )
        await RagService(self.db).ingest(
            project_id=project_id,
            content=f"Visual bible: {style_prompt_fragment(style)}",
            asset_type="style",
            memory_status="CANON",
            metadata={"source": "canon_patch"},
        )
        await self.events.emit("CANON_UPDATED", project_id=project_id, payload={"locks": style["locks"]})
        return await self.snapshot(owner, project_id)

    def _format_context(
        self,
        project: Project,
        story: Story,
        facts: list[StoryFact],
        locked_looks: list[dict[str, Any]],
        locations: list[Location],
        style: dict[str, Any],
    ) -> str:
        lines = [
            f"CANON for {project.title}",
            f"Format: {project.format} · mode: {style.get('mode')}",
            f"Logline: {story.logline or project.logline or '—'}",
            f"Premise: {story.premise or project.premise or '—'}",
            f"Tone: {story.tone or '—'}",
            f"Visual bible: {style_prompt_fragment(style) or 'unset'}",
            "Locks: "
            + ", ".join(f"{k}={'ON' if v else 'off'}" for k, v in (style.get('locks') or {}).items()),
        ]
        if locked_looks:
            lines.append("Characters:")
            for look in locked_looks:
                lock = "LOCKED LOOK" if look.get("locked") else "no look yet"
                bits = [look["name"], look.get("age"), look.get("appearance"), look.get("clothing"), lock]
                if look.get("prompt"):
                    bits.append(f"look prompt: {str(look['prompt'])[:180]}")
                lines.append("- " + ", ".join(p for p in bits if p))
        if locations:
            lines.append("Locations:")
            for loc in locations:
                lines.append(f"- {loc.name}: {loc.visual_style or loc.description or ''}")
        canon_facts = [f for f in facts if (f.status or "CANON") == "CANON"]
        if canon_facts:
            lines.append("Facts:")
            for f in canon_facts[:20]:
                lines.append(f"- {f.key}: {f.value}")
        lines.append("Do not silently change locked canon. Propose a suggestion instead.")
        return "\n".join(lines)
