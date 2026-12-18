"""Natural-language timeline edits as suggestions with Apply / Undo."""

from __future__ import annotations

import re
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.models import CreativeSuggestion, User
from app.services.story_service import ScreenplayService
from app.services.timeline_service import TimelineService


class TimelineTalkService:
    def __init__(self, db: AsyncSession):
        self.db = db
        self.timeline = TimelineService(db)
        self.screenplay = ScreenplayService(db)

    async def propose(self, owner: User, project_id: str, instruction: str) -> CreativeSuggestion:
        timeline = await self.timeline.get_or_create(owner, project_id)
        shots = await self.screenplay.list_shots(owner, project_id)
        plan = self._plan(instruction, timeline, shots)
        sug = CreativeSuggestion(
            project_id=project_id,
            suggestion_type="TIMELINE_EDIT",
            title="Timeline edit",
            body=plan["summary"],
            payload={
                "action": "TIMELINE_EDIT",
                "instruction": instruction,
                "ops": plan["ops"],
                "undo": plan["undo"],
            },
            status="PENDING",
        )
        self.db.add(sug)
        await self.db.commit()
        await self.db.refresh(sug)
        return sug

    async def apply_ops(self, owner: User, project_id: str, ops: list[dict[str, Any]]) -> dict[str, Any]:
        applied = []
        for op in ops:
            kind = op.get("kind")
            if kind == "update_clip":
                clip = await self.timeline.update_clip(owner, project_id, op["clip_id"], op.get("fields") or {})
                applied.append({"clip_id": clip.id, "kind": kind})
            elif kind == "delete_clip":
                await self.timeline.delete_clip(owner, project_id, op["clip_id"])
                applied.append({"clip_id": op["clip_id"], "kind": kind})
            elif kind == "mute_track":
                timeline = await self.timeline.get_or_create(owner, project_id)
                track = next((t for t in timeline.tracks if t.id == op.get("track_id")), None)
                if track:
                    track.muted = True
                    await self.db.commit()
                    applied.append({"track_id": track.id, "kind": kind})
        return {"applied": applied}

    async def undo_ops(self, owner: User, project_id: str, undo: list[dict[str, Any]]) -> dict[str, Any]:
        restored = []
        for op in undo:
            kind = op.get("kind")
            if kind == "restore_clip":
                clip = await self.timeline.update_clip(owner, project_id, op["clip_id"], op.get("fields") or {})
                restored.append(clip.id)
            elif kind == "unmute_track":
                timeline = await self.timeline.get_or_create(owner, project_id)
                track = next((t for t in timeline.tracks if t.id == op.get("track_id")), None)
                if track:
                    track.muted = False
                    await self.db.commit()
                    restored.append(track.id)
        return {"restored": restored}

    def _plan(self, instruction: str, timeline, shots) -> dict[str, Any]:
        m = instruction.lower()
        ops: list[dict[str, Any]] = []
        undo: list[dict[str, Any]] = []
        notes: list[str] = []
        video = next((t for t in timeline.tracks if t.track_type == "VIDEO"), None)
        music = next((t for t in timeline.tracks if t.track_type == "MUSIC"), None)

        shot_n = None
        n = re.search(r"shot\s*(\d+)", m)
        if n:
            shot_n = int(n.group(1))
        target_shot = None
        if shot_n:
            target_shot = next((s for s in shots if s.number == shot_n), None)
            if not target_shot and 1 <= shot_n <= len(shots):
                target_shot = shots[shot_n - 1]

        seconds = 2.0
        sec_m = re.search(r"(\d+(?:\.\d+)?)\s*seconds?", m)
        if sec_m:
            seconds = float(sec_m.group(1))

        if video and target_shot and ("shorter" in m or "trim" in m or "cut" in m):
            clip = next((c for c in video.clips if c.shot_id == target_shot.id), video.clips[shot_n - 1] if video.clips and shot_n and shot_n <= len(video.clips) else None)
            if clip:
                new_end = max(clip.start_sec + 0.5, (clip.end_sec or 0) - seconds)
                ops.append({"kind": "update_clip", "clip_id": clip.id, "fields": {"end_sec": new_end}})
                undo.append({"kind": "restore_clip", "clip_id": clip.id, "fields": {"end_sec": clip.end_sec}})
                notes.append(f"Shorten {clip.label or 'clip'} by {seconds:.1f}s (end {clip.end_sec:.1f} → {new_end:.1f}).")

        if music and ("remove the music" in m or "mute the music" in m or "no music" in m):
            ops.append({"kind": "mute_track", "track_id": music.id})
            undo.append({"kind": "unmute_track", "track_id": music.id})
            notes.append("Mute the music track.")

        if "closer" in m and target_shot:
            notes.append(
                f"Replace “{target_shot.title}” with a closer angle — Accept still only edits timing here; "
                "change shot_size to CLOSE_UP in Studio, then regenerate frames."
            )

        if "slower" in m and "transition" in m and video and len(video.clips) >= 2:
            clip = video.clips[-1]
            ops.append({"kind": "update_clip", "clip_id": clip.id, "fields": {"transition_in": "dissolve"}})
            undo.append({"kind": "restore_clip", "clip_id": clip.id, "fields": {"transition_in": clip.transition_in}})
            notes.append("Set a dissolve on the last clip.")

        if not notes:
            notes.append("Could not parse a safe edit. Try: “Make shot 1 two seconds shorter” or “Remove the music”.")

        return {"ops": ops, "undo": undo, "summary": " ".join(notes)}


class ImportService:
    def __init__(self, db: AsyncSession):
        self.db = db
        from app.services.story_service import CharacterService, LocationService, StoryService

        self.story = StoryService(db)
        self.characters = CharacterService(db)
        self.locations = LocationService(db)
        self.screenplay = ScreenplayService(db)

    async def import_text(self, owner: User, project_id: str, text: str) -> dict[str, Any]:
        text = (text or "").strip()
        if len(text) < 20:
            raise ValueError("Paste a longer story, outline, or screenplay.")
        names = self._guess_names(text)
        loc_names = self._guess_locations(text)
        first = text.split("\n")[0][:180]
        await self.story.update_story(
            owner,
            project_id,
            {
                "premise": text[:1500],
                "logline": first,
                "idea": text[:800],
            },
        )
        created_chars = []
        existing = {c.name.lower() for c in await self.characters.list(owner, project_id)}
        for name in names[:8]:
            if name.lower() in existing:
                continue
            ch = await self.characters.create(owner, project_id, {"name": name, "background": f"Imported from text mentioning {name}."})
            created_chars.append(ch.name)
            existing.add(name.lower())
        created_locs = []
        existing_l = {loc.name.lower() for loc in await self.locations.list(owner, project_id)}
        for name in loc_names[:6]:
            if name.lower() in existing_l:
                continue
            loc = await self.locations.create(owner, project_id, {"name": name, "description": "Imported location"})
            created_locs.append(loc.name)
        scene = None
        scenes = await self.screenplay.list_scenes(owner, project_id)
        if not scenes:
            scene = await self.screenplay.create_scene(
                owner,
                project_id,
                {"title": "Imported opening", "description": text[:600], "purpose": "Adapted from imported text"},
            )
        return {
            "characters": created_chars,
            "locations": created_locs,
            "scene_id": scene.id if scene else (scenes[0].id if scenes else None),
            "logline": first,
        }

    def _guess_names(self, text: str) -> list[str]:
        found = re.findall(r"\b([A-Z][a-z]{2,15})\b", text)
        skip = {
            "The", "This", "That", "Then", "When", "After", "Before", "And", "But",
            "INT", "EXT", "Fade", "Cut", "Scene", "Chapter", "Act", "Episode",
        }
        counts: dict[str, int] = {}
        for n in found:
            if n in skip:
                continue
            counts[n] = counts.get(n, 0) + 1
        ranked = sorted(counts, key=lambda k: counts[k], reverse=True)
        return [n for n in ranked if counts[n] >= 2][:8] or ranked[:3]

    def _guess_locations(self, text: str) -> list[str]:
        hits = re.findall(r"(?:INT\.|EXT\.)\s*([A-Z][A-Z \-/]{2,40})", text)
        named = re.findall(r"\b(?:in|at|inside|outside)\s+(?:the\s+)?([A-Z][a-z]+(?:\s+[A-Z][a-z]+)?)", text)
        out = []
        for h in hits + named:
            h = h.strip().title()
            if h and h not in out:
                out.append(h)
        return out
