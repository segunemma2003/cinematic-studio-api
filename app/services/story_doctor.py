"""Story Doctor + continuity flags — propose issues, never silent-canon."""

from __future__ import annotations

import json
import re
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.models import CreativeSuggestion, User
from app.providers.registry import get_providers
from app.services.canon_service import CanonService
from app.services.story_service import CharacterService, ScreenplayService, StoryService


class StoryDoctorService:
    def __init__(self, db: AsyncSession):
        self.db = db
        self.canon = CanonService(db)
        self.story = StoryService(db)
        self.characters = CharacterService(db)
        self.screenplay = ScreenplayService(db)
        self.providers = get_providers()

    async def diagnose(self, owner: User, project_id: str) -> dict[str, Any]:
        story = await self.story.get_or_create_main_story(owner, project_id)
        characters = await self.characters.list(owner, project_id)
        scenes = await self.screenplay.list_scenes(owner, project_id)
        shots = await self.screenplay.list_shots(owner, project_id)
        issues = self._heuristic(story, characters, scenes, shots)
        issues.extend(self._llm_issues(story, characters, scenes, shots))
        # de-dupe by title
        seen: set[str] = set()
        unique = []
        for issue in issues:
            key = str(issue.get("title") or "").lower()
            if key and key not in seen:
                seen.add(key)
                unique.append(issue)
        sug = CreativeSuggestion(
            project_id=project_id,
            suggestion_type="STORY_DOCTOR",
            title=f"Story Doctor — {len(unique)} issue(s)",
            body=self._body(unique),
            payload={"action": "STORY_DOCTOR", "issues": unique},
            status="PENDING",
        )
        self.db.add(sug)
        await self.db.commit()
        await self.db.refresh(sug)
        return {"suggestion": sug, "issues": unique}

    def _heuristic(self, story, characters, scenes, shots) -> list[dict[str, Any]]:
        issues: list[dict[str, Any]] = []
        if not (story.stakes or "").strip():
            issues.append(
                {
                    "code": "unclear_stakes",
                    "title": "Unclear stakes",
                    "why": "The audience does not know what is lost if the hero fails.",
                    "fix": "Add a one-line stake (kingdom, life, love, identity).",
                    "apply": {"story": {"stakes": "If they fail, the world they love is gone forever."}},
                }
            )
        if not (story.conflict or "").strip():
            issues.append(
                {
                    "code": "weak_conflict",
                    "title": "Missing central conflict",
                    "why": "Scenes will drift without an opposing force.",
                    "fix": "Name the antagonist force and what they want.",
                    "apply": {"story": {"conflict": "The hero must confront the force that took everything."}},
                }
            )
        if not characters:
            issues.append(
                {
                    "code": "no_characters",
                    "title": "No characters in canon",
                    "why": "Storyboard cannot lock looks without a lead.",
                    "fix": "Create a lead in Characters or Chat.",
                    "apply": None,
                }
            )
        for c in characters:
            if not (c.motivation or "").strip():
                issues.append(
                    {
                        "code": "weak_motivation",
                        "title": f"Weak motivation — {c.name}",
                        "why": "Without want, the character is a costume.",
                        "fix": f"Write what {c.name} wants and fears.",
                        "apply": {"character_id": c.id, "character": {"motivation": "Must uncover the truth before it costs everything."}},
                    }
                )
            if not (c.arc or "").strip():
                issues.append(
                    {
                        "code": "weak_arc",
                        "title": f"No character arc — {c.name}",
                        "why": "The audience needs a before/after.",
                        "fix": "State how they change by the end.",
                        "apply": {"character_id": c.id, "character": {"arc": "From denial to owning the cost of power."}},
                    }
                )
            selected = any(getattr(r, "is_selected", False) for r in (c.references or []))
            if not selected:
                issues.append(
                    {
                        "code": "no_look",
                        "title": f"No locked look — {c.name}",
                        "why": "Generation will drift without a canonical appearance.",
                        "fix": "Generate 3 looks and lock one.",
                        "apply": None,
                    }
                )
        if len(scenes) >= 2:
            texts = [(s.description or s.title or "").lower() for s in scenes]
            for i, a in enumerate(texts):
                for j, b in enumerate(texts[i + 1 :], start=i + 1):
                    if a and b and a[:80] == b[:80]:
                        issues.append(
                            {
                                "code": "repeated_scenes",
                                "title": "Repeated scene pattern",
                                "why": f"“{scenes[i].title}” and “{scenes[j].title}” read as the same beat.",
                                "fix": "Merge them or change the second scene’s purpose.",
                                "apply": None,
                            }
                        )
                        break
        sizes = [s.shot_size for s in shots[:8]]
        if len(sizes) >= 4 and len(set(sizes)) == 1:
            issues.append(
                {
                    "code": "visual_rhythm",
                    "title": "No shot variety",
                    "why": "A run of identical sizes feels flat.",
                    "fix": "Use Make it cinematic for wide / insert / POV / reaction coverage.",
                    "apply": None,
                }
            )
        if not shots and scenes:
            issues.append(
                {
                    "code": "no_shots",
                    "title": "Scenes without shots",
                    "why": "A scene is not yet directed.",
                    "fix": "Run Make it cinematic on the opening scene.",
                    "apply": None,
                }
            )
        return issues

    def _llm_issues(self, story, characters, scenes, shots) -> list[dict[str, Any]]:
        if getattr(self.providers.llm, "name", "").startswith("mock"):
            return []
        blob = json.dumps(
            {
                "logline": story.logline,
                "premise": story.premise,
                "stakes": story.stakes,
                "conflict": story.conflict,
                "characters": [{"name": c.name, "motivation": c.motivation, "arc": c.arc} for c in characters],
                "scenes": [{"title": s.title, "purpose": s.purpose} for s in scenes[:12]],
            }
        )
        try:
            result = self.providers.llm.generate_text(
                "You are a story doctor. Return JSON only: "
                '{"issues":[{"code":"","title":"","why":"","fix":""}]}',
                blob[:6000],
                max_tokens=800,
            )
            match = re.search(r"\{[\s\S]*\}", result.text)
            if not match:
                return []
            data = json.loads(match.group(0))
            return list(data.get("issues") or [])[:8]
        except Exception:
            return []

    def _body(self, issues: list[dict[str, Any]]) -> str:
        if not issues:
            return "No structural issues found. Keep iterating in Studio."
        lines = ["Issues found. Accept applies suggested copy-only fixes; looks/shots stay yours.", ""]
        for i, issue in enumerate(issues, 1):
            lines.append(f"{i}. {issue.get('title')}")
            lines.append(f"   Why: {issue.get('why')}")
            lines.append(f"   Fix: {issue.get('fix')}")
        return "\n".join(lines)


class ContinuityEngine:
    def __init__(self, db: AsyncSession):
        self.db = db
        self.canon = CanonService(db)
        self.characters = CharacterService(db)
        self.screenplay = ScreenplayService(db)
        self.story = StoryService(db)

    async def analyze(self, owner: User, project_id: str) -> dict[str, Any]:
        snap = await self.canon.snapshot(owner, project_id)
        characters = await self.characters.list(owner, project_id)
        scenes = await self.screenplay.list_scenes(owner, project_id)
        shots = await self.screenplay.list_shots(owner, project_id)
        flags: list[dict[str, Any]] = []
        for look in snap.get("locked_looks") or []:
            if not look.get("locked"):
                flags.append(
                    {
                        "kind": "character_look",
                        "severity": "warn",
                        "message": f"{look.get('name')} has no locked look — later frames will drift.",
                    }
                )
        times = [s.time_of_day for s in scenes if s.time_of_day]
        if len(set(t.upper() for t in times)) > 2 and not any(
            (f.key or "").lower() in ("time", "day", "chronology") for f in snap.get("facts") or []
        ):
            flags.append(
                {
                    "kind": "time_of_day",
                    "severity": "info",
                    "message": "Scenes jump time of day with no chronology fact in canon.",
                }
            )
        for shot in shots:
            scene = next((s for s in scenes if s.id == shot.scene_id), None)
            if scene and not scene.location_id:
                flags.append(
                    {
                        "kind": "location",
                        "severity": "info",
                        "message": f"Shot “{shot.title or shot.number}” has a scene with no location.",
                    }
                )
        clothing = [(c.name, (c.clothing or "").strip().lower()) for c in characters if (c.clothing or "").strip()]
        if len(clothing) >= 1:
            for shot in shots:
                prompt = (shot.visual_prompt or "").lower()
                for name, clothes in clothing:
                    if name.lower() in prompt and clothes and clothes.split(",")[0] not in prompt:
                        flags.append(
                            {
                                "kind": "costume",
                                "severity": "warn",
                                "message": f"{name} costume (“{clothes[:60]}”) may be missing from shot “{shot.title}”.",
                            }
                        )
                        break
        return {"flags": flags, "count": len(flags)}
