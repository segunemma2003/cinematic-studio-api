"""AI Director — proposed cinematic shot plans (suggestions, not silent canon)."""

from __future__ import annotations

import json
import re
from typing import Any, Optional

from sqlalchemy.ext.asyncio import AsyncSession

from app.models import CreativeSuggestion, Scene, User
from app.providers.registry import get_providers
from app.rag.service import RagService
from app.services.canon_service import CanonService, apply_visual_bible
from app.services.events import EventBus
from app.services.project_service import ProjectService
from app.services.story_service import CharacterService, ScreenplayService, StoryService

SHOT_TEMPLATE = (
    {
        "title": "Establishing",
        "shot_size": "WIDE",
        "camera_movement": "STATIC",
        "duration_sec": 5.0,
        "role": "establishing wide",
    },
    {
        "title": "Approach",
        "shot_size": "MEDIUM",
        "camera_movement": "TRACKING",
        "duration_sec": 6.0,
        "role": "tracking coverage",
    },
    {
        "title": "Insert",
        "shot_size": "EXTREME_CLOSE_UP",
        "camera_movement": "STATIC",
        "duration_sec": 3.0,
        "role": "insert detail",
    },
    {
        "title": "POV reveal",
        "shot_size": "POV",
        "camera_movement": "DOLLY",
        "duration_sec": 5.0,
        "role": "point-of-view reveal",
    },
    {
        "title": "Reaction",
        "shot_size": "CLOSE_UP",
        "camera_movement": "STATIC",
        "duration_sec": 4.0,
        "role": "emotional close-up",
    },
)


class DirectorService:
    def __init__(self, db: AsyncSession):
        self.db = db
        self.projects = ProjectService(db)
        self.canon = CanonService(db)
        self.story = StoryService(db)
        self.characters = CharacterService(db)
        self.screenplay = ScreenplayService(db)
        self.events = EventBus(db)
        self.providers = get_providers()

    async def propose_cinematic(
        self,
        owner: User,
        project_id: str,
        *,
        scene_id: Optional[str] = None,
        text: Optional[str] = None,
    ) -> CreativeSuggestion:
        project = await self.projects.get_owned(owner, project_id)
        style = await self.canon.style_profile(owner, project_id)
        story = await self.story.get_or_create_main_story(owner, project_id)
        characters = await self.characters.list(owner, project_id)
        scenes = await self.screenplay.list_scenes(owner, project_id)
        scene: Scene | None = next((s for s in scenes if s.id == scene_id), None) if scene_id else None
        beat = (text or "").strip()
        if not beat and scene:
            beat = scene.description or scene.title or ""
        if not beat:
            beat = story.logline or project.logline or project.title or "a cinematic scene"

        lead = characters[0] if characters else None
        location_note = scene.visual_direction if scene else None
        shots = self._plan_shots(beat, style, lead_name=lead.name if lead else None, extra=location_note)

        scene_payload = {
            "title": (scene.title if scene else None) or self._scene_title(beat),
            "description": beat[:800],
            "time_of_day": (scene.time_of_day if scene else None) or "NIGHT",
            "purpose": (scene.purpose if scene else None) or "Cinematic coverage of the beat",
            "visual_direction": scene.visual_direction if scene else beat[:240],
            "character_ids": list(scene.character_ids) if scene and scene.character_ids else [c.id for c in characters[:2]],
            "location_id": scene.location_id if scene else None,
        }
        payload = {
            "action": "DIRECT_SCENE",
            "scene_id": scene.id if scene else None,
            "scene": scene_payload,
            "shots": shots,
        }
        body_lines = [
            "Proposed cinematic coverage. Accept to create these shots in Studio.",
            "This does not lock storyboard frames — generate 3 options per shot after Accept.",
            "",
            *[f"{i + 1}. {s['title']} — {s['shot_size'].replace('_', ' ')} / {s['camera_movement']}" for i, s in enumerate(shots)],
        ]
        sug = CreativeSuggestion(
            project_id=project_id,
            suggestion_type="DIRECT_SCENE",
            title=f"Make it cinematic — {scene_payload['title']}",
            body="\n".join(body_lines),
            payload=payload,
            status="PENDING",
        )
        self.db.add(sug)
        await self.db.commit()
        await self.db.refresh(sug)
        await RagService(self.db).ingest(
            project_id=project_id,
            content=f"Director proposal: {sug.title}\n{sug.body}",
            asset_type="note",
            memory_status="SUGGESTION",
            metadata={"suggestion_id": sug.id, "status": "SUGGESTION"},
        )
        await self.events.emit(
            "DIRECTOR_PLAN",
            project_id=project_id,
            payload={"suggestion_id": sug.id, "shot_count": len(shots)},
        )
        return sug

    def _scene_title(self, beat: str) -> str:
        first = beat.strip().split(".")[0].strip()
        return (first[:72] if first else "Cinematic scene") or "Cinematic scene"

    def _plan_shots(
        self,
        beat: str,
        style: dict[str, Any],
        *,
        lead_name: Optional[str],
        extra: Optional[str],
    ) -> list[dict[str, Any]]:
        refined = self._llm_shots(beat, style, lead_name)
        rows = refined or list(SHOT_TEMPLATE)
        shots: list[dict[str, Any]] = []
        for i, row in enumerate(rows[:6]):
            title = str(row.get("title") or SHOT_TEMPLATE[i % len(SHOT_TEMPLATE)]["title"])
            size = str(row.get("shot_size") or SHOT_TEMPLATE[i % len(SHOT_TEMPLATE)]["shot_size"]).upper()
            move = str(row.get("camera_movement") or SHOT_TEMPLATE[i % len(SHOT_TEMPLATE)]["camera_movement"]).upper()
            role = str(row.get("role") or title)
            prompt = apply_visual_bible(
                ", ".join(
                    p
                    for p in [
                        f"{role}: {beat[:220]}",
                        lead_name and f"featuring {lead_name} locked canon look",
                        extra,
                        f"{size.replace('_', ' ').lower()} shot",
                        f"{move.replace('_', ' ').lower()} camera",
                    ]
                    if p
                ),
                style,
            )
            shots.append(
                {
                    "title": title,
                    "number": i + 1,
                    "shot_size": size,
                    "camera_movement": move,
                    "duration_sec": float(row.get("duration_sec") or 5),
                    "lighting": style.get("lighting") or "motivated cinematic lighting",
                    "mood": None,
                    "lens": style.get("lens") or None,
                    "visual_prompt": prompt,
                    "description": role,
                }
            )
        return shots

    def _llm_shots(self, beat: str, style: dict[str, Any], lead_name: Optional[str]) -> list[dict[str, Any]] | None:
        system = "You are a film director. Return JSON only."
        user = (
            "Break this scene into 5 cinematic shots. Return JSON: "
            '{"shots":[{"title":"","shot_size":"WIDE|MEDIUM|CLOSE_UP|EXTREME_CLOSE_UP|POV|OVER_SHOULDER",'
            '"camera_movement":"STATIC|PAN|TILT|DOLLY|TRACKING|CRANE|HANDHELD|ZOOM","duration_sec":5,"role":""}]}\n'
            f"Scene: {beat}\nLead: {lead_name or 'unspecified'}\nStyle: {style.get('mode')}"
        )
        try:
            result = self.providers.llm.generate_text(system, user, max_tokens=800)
            match = re.search(r"\{[\s\S]*\}", result.text)
            if not match:
                return None
            data = json.loads(match.group(0))
            shots = data.get("shots") if isinstance(data, dict) else data
            if isinstance(shots, list) and shots:
                return shots
        except Exception:
            return None
        return None
