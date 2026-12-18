"""AI Orchestrator — intent → RAG → tools → artifacts → rich chat response."""

from __future__ import annotations

import json
import re
from typing import Any, Callable, Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.models import Conversation, CreativeSuggestion, Message, User
from app.providers.registry import get_providers
from app.rag.service import RagService
from app.services.canon_service import CanonService, apply_visual_bible, locks_of
from app.services.cost_service import CostService
from app.services.director_service import DirectorService
from app.services.events import EventBus
from app.services.project_service import ProjectService
from app.services.story_doctor import ContinuityEngine, StoryDoctorService
from app.services.timeline_talk import TimelineTalkService
from app.services.story_service import (
    CharacterService,
    LocationService,
    ScreenplayService,
    StoryService,
    WorldService,
)
from app.services.timeline_service import AssetService, TimelineService


TOOL_SPECS = [
    {"name": "update_story", "description": "Update story premise/logline/synopsis/theme/etc."},
    {"name": "create_character", "description": "Create a structured character"},
    {"name": "create_location", "description": "Create a location"},
    {"name": "create_world_entity", "description": "Create world-building entity"},
    {"name": "create_episode", "description": "Create an episode"},
    {"name": "create_scene", "description": "Create a scene"},
    {"name": "create_shot", "description": "Create a cinematic shot"},
    {"name": "create_suggestion", "description": "Create a creative suggestion for accept/reject"},
    {"name": "create_story_branch", "description": "Branch an alternate story version"},
    {"name": "generate_image", "description": "Queue/generate an image concept (requires confirm for cost)"},
    {"name": "make_cinematic", "description": "Propose a cinematic shot plan as a suggestion (does not write canon until Accept)"},
    {"name": "diagnose_story", "description": "Run Story Doctor and return issues as a suggestion"},
    {"name": "check_continuity", "description": "Flag continuity problems from canon, looks, shots, and time of day"},
    {"name": "propose_timeline_edit", "description": "Natural-language timeline change with Apply/Undo (does not apply until Accept)"},
    {"name": "search_project", "description": "Search project memory"},
]


class Orchestrator:
    """Central intelligence layer for Chat ↔ Studio shared project state."""

    def __init__(self, db: AsyncSession):
        self.db = db
        self.settings = get_settings()
        self.providers = get_providers()
        self.projects = ProjectService(db)
        self.story = StoryService(db)
        self.characters = CharacterService(db)
        self.locations = LocationService(db)
        self.world = WorldService(db)
        self.screenplay = ScreenplayService(db)
        self.assets = AssetService(db)
        self.timeline = TimelineService(db)
        self.rag = RagService(db)
        self.cost = CostService(db)
        self.events = EventBus(db)
        self.canon = CanonService(db)
        self.director = DirectorService(db)
        self.doctor = StoryDoctorService(db)
        self.continuity = ContinuityEngine(db)
        self.timeline_talk = TimelineTalkService(db)

    async def ensure_conversation(self, owner: User, project_id: str) -> Conversation:
        await self.projects.get_owned(owner, project_id)
        result = await self.db.execute(
            select(Conversation)
            .where(Conversation.project_id == project_id, Conversation.is_primary.is_(True))
            .limit(1)
        )
        conv = result.scalar_one_or_none()
        if conv:
            return conv
        conv = Conversation(project_id=project_id, title="Creative Chat", is_primary=True)
        self.db.add(conv)
        await self.db.commit()
        await self.db.refresh(conv)
        return conv

    async def list_messages(self, owner: User, project_id: str, limit: int = 100) -> list[Message]:
        conv = await self.ensure_conversation(owner, project_id)
        result = await self.db.execute(
            select(Message)
            .where(Message.conversation_id == conv.id)
            .order_by(Message.created_at.asc())
            .limit(limit)
        )
        return list(result.scalars().all())

    async def chat(
        self,
        owner: User,
        project_id: str,
        message: str,
        *,
        confirm_expensive: bool = False,
        persist: bool = True,
    ) -> dict[str, Any]:
        project = await self.projects.get_owned(owner, project_id)
        conv = await self.ensure_conversation(owner, project_id)
        await self.cost.charge(
            owner,
            credits=self.settings.chat_credit_cost,
            operation="chat",
            provider=self.providers.llm.name,
            project_id=project_id,
            confirm_expensive=True,
        )

        intent = self._detect_intent(message)

        if intent == "affirm":
            applied = await self.apply_latest_pending(owner, project_id)
            if not applied:
                reply_text = (
                    "Nothing is pending to accept. Tell me what to create — "
                    "a character, scene, shot, music, or story refinement."
                )
                blocks = [{"type": "TEXT", "text": reply_text}]
            else:
                reply_text = applied["reply"]
                blocks = [{"type": "TEXT", "text": reply_text}, *applied.get("blocks", [])]
            if persist:
                self.db.add(
                    Message(
                        conversation_id=conv.id,
                        project_id=project_id,
                        role="user",
                        content=message,
                        blocks=[{"type": "TEXT", "text": message}],
                    )
                )
                assistant = Message(
                    conversation_id=conv.id,
                    project_id=project_id,
                    role="assistant",
                    content=reply_text,
                    blocks=blocks,
                )
                self.db.add(assistant)
                from app.models import ChatMessage

                self.db.add(ChatMessage(project_id=project_id, role="user", content=message))
                self.db.add(ChatMessage(project_id=project_id, role="assistant", content=reply_text))
                await self.db.commit()
                await self.db.refresh(assistant)
                return {
                    "reply": reply_text,
                    "blocks": blocks,
                    "citations": [],
                    "tool_calls": [],
                    "message_id": assistant.id,
                    "intent": intent,
                    "credits_remaining": owner.credits,
                }
            return {
                "reply": reply_text,
                "blocks": blocks,
                "citations": [],
                "tool_calls": [],
                "message_id": None,
                "intent": intent,
                "credits_remaining": owner.credits,
            }

        chunks = await self.rag.retrieve(project_id=project.id, query=message, top_k=8)
        context = self.rag.format_context(chunks)
        canon_text = await self.canon.generation_context(owner, project_id)

        # Structured project snapshot for tool decisions
        characters = await self.characters.list(owner, project_id)
        scenes = await self.screenplay.list_scenes(owner, project_id)
        story = await self.story.get_or_create_main_story(owner, project_id)

        system = (
            "You are an AI creative partner (writer, director, producer) for a cinematic studio. "
            "Chat and Studio share one project state. Be concrete. Prefer structured creative actions. "
            "When useful, emit a TOOLS JSON block with tool calls. "
            "Never invent destructive overwrites; prefer suggestions for major changes. "
            "Locked canon (looks, visual bible, locks) must not be silently changed — emit make_cinematic "
            "or create_suggestion instead of overwriting.\n"
            f"Available tools: {json.dumps(TOOL_SPECS)}\n"
            "If tools are needed, append:\n"
            "```tools\n"
            '[{"name":"create_character","args":{"name":"..."}}]\n'
            "```"
        )
        user_prompt = (
            f"Project: {project.title} ({project.project_type}/{project.format})\n"
            f"Story logline: {story.logline or project.logline}\n"
            f"Characters: {', '.join(c.name for c in characters) or 'none'}\n"
            f"Scenes: {len(scenes)}\n"
            f"Detected intent: {intent}\n\n"
            f"PROJECT CANON:\n{canon_text}\n\n"
            f"PROJECT MEMORY:\n{context}\n\n"
            f"USER:\n{message}"
        )
        llm = self.providers.llm.generate_text(system, user_prompt)
        reply_text, tool_calls = self._parse_tools(llm.text)

        # Never surface the internal prompt scaffold as the assistant reply
        if "PROJECT MEMORY:" in reply_text or "Detected intent:" in reply_text or reply_text.strip() == user_prompt.strip():
            reply_text = (
                "Got it. I loaded your project context and have a next step below — "
                "accept it, or tell me to create characters, scenes, shots, or visuals."
            )

        # Heuristic auto-tools when model is mock / missed tools
        if not tool_calls:
            tool_calls = self._heuristic_tools(intent, message, project.title)

        blocks: list[dict[str, Any]] = [{"type": "TEXT", "text": reply_text}]
        executed: list[dict[str, Any]] = []

        for call in tool_calls:
            result = await self._execute_tool(
                owner, project_id, call, confirm_expensive=confirm_expensive
            )
            executed.append(result)
            if result.get("block"):
                blocks.append(result["block"])

        citations = [{"chunk_id": c["id"], "asset_type": c["asset_type"], "score": c["score"]} for c in chunks]
        message_id = None
        if persist:
            self.db.add(
                Message(
                    conversation_id=conv.id,
                    project_id=project_id,
                    role="user",
                    content=message,
                    blocks=[{"type": "TEXT", "text": message}],
                )
            )
            assistant = Message(
                conversation_id=conv.id,
                project_id=project_id,
                role="assistant",
                content=reply_text,
                blocks=blocks,
                citations=citations,
                tool_calls=executed,
            )
            self.db.add(assistant)
            # Legacy mirror for old clients
            from app.models import ChatMessage

            self.db.add(ChatMessage(project_id=project_id, role="user", content=message))
            self.db.add(
                ChatMessage(project_id=project_id, role="assistant", content=reply_text, citations=citations)
            )
            await self.db.commit()
            await self.db.refresh(assistant)
            message_id = assistant.id
            await self.events.emit(
                "MESSAGE_CREATED", project_id=project_id, payload={"message_id": message_id}
            )

        return {
            "reply": reply_text,
            "blocks": blocks,
            "citations": citations,
            "tool_calls": executed,
            "message_id": message_id,
            "intent": intent,
            "credits_remaining": owner.credits,
        }

    def _detect_intent(self, message: str) -> str:
        m = message.lower().strip()
        if re.fullmatch(
            r"(yes|yeah|yep|yup|ok|okay|sure|accept|approved?|go ahead|do it|make it official|"
            r"sounds good|let'?s do it|proceed|confirm|agreed?)[.!]*",
            m,
        ):
            return "affirm"
        if "cinematic" in m or "shot plan" in m or "break this into shots" in m:
            return "direct"
        if any(w in m for w in ("story doctor", "plot hole", "pacing", "diagnose")):
            return "doctor"
        if "continuity" in m:
            return "continuity"
        if any(w in m for w in ("shorter", "remove the music", "timeline", "two seconds")):
            return "edit_timeline"
        if any(w in m for w in ("character", "protagonist", "villain", "hero")):
            return "character"
        if any(w in m for w in ("location", "world", "kingdom", "city")):
            return "world"
        if any(w in m for w in ("scene", "episode", "act")):
            return "screenplay"
        if any(w in m for w in ("shot", "camera", "storyboard")):
            return "cinematography"
        if any(w in m for w in ("image", "visual", "concept art")):
            return "image"
        if any(w in m for w in ("video", "film", "movie", "trailer")):
            return "video"
        if any(w in m for w in ("music", "score", "soundtrack")):
            return "music"
        if any(w in m for w in ("voice", "narrat", "sfx", "sound")):
            return "audio"
        if any(w in m for w in ("tiktok", "short", "reel", "youtube", "publish")):
            return "social"
        if any(w in m for w in ("improve", "story", "premise", "logline", "ending", "refine")):
            return "story"
        return "general"

    def _parse_tools(self, text: str) -> tuple[str, list[dict[str, Any]]]:
        match = re.search(r"```tools\s*([\s\S]*?)```", text)
        if not match:
            return text.strip(), []
        clean = (text[: match.start()] + text[match.end() :]).strip()
        try:
            calls = json.loads(match.group(1))
            if isinstance(calls, dict):
                calls = [calls]
            return clean, list(calls)
        except Exception:
            return clean, []

    def _heuristic_tools(self, intent: str, message: str, title: str) -> list[dict[str, Any]]:
        if intent == "direct":
            return [{"name": "make_cinematic", "args": {"text": message[:800]}}]
        if intent == "doctor":
            return [{"name": "diagnose_story", "args": {}}]
        if intent == "continuity":
            return [{"name": "check_continuity", "args": {}}]
        if intent == "edit_timeline":
            return [{"name": "propose_timeline_edit", "args": {"instruction": message[:500]}}]
        if intent == "character":
            name = "Unnamed Character"
            # crude name extraction after "named" / "called"
            m = re.search(r"(?:named|called)\s+([A-Z][a-zA-Z]+)", message)
            if m:
                name = m.group(1)
            return [
                {
                    "name": "create_character",
                    "args": {
                        "name": name,
                        "personality": "To be developed",
                        "motivation": "Driven by the story conflict",
                        "background": message[:400],
                    },
                },
                {
                    "name": "create_suggestion",
                    "args": {
                        "suggestion_type": "CHARACTER",
                        "title": f"Develop {name}",
                        "body": "Expand arc, relationships, and visual references in Studio.",
                    },
                },
            ]
        if intent == "story":
            return [
                {
                    "name": "update_story",
                    "args": {"premise": message[:800], "idea": message[:800]},
                },
                {
                    "name": "create_suggestion",
                    "args": {
                        "suggestion_type": "STORY",
                        "title": "Story direction",
                        "body": "Consider strengthening conflict and stakes before locking canon.",
                        "payload": {"source": message[:200]},
                    },
                },
            ]
        if intent == "screenplay":
            return [
                {
                    "name": "create_scene",
                    "args": {
                        "title": "New Scene",
                        "description": message[:600],
                        "purpose": "Advance plot / character",
                        "number": 1,
                    },
                }
            ]
        if intent == "cinematography":
            return [
                {
                    "name": "create_shot",
                    "args": {
                        "title": "Suggested shot",
                        "description": message[:400],
                        "shot_size": "WIDE",
                        "camera_movement": "DOLLY",
                        "visual_prompt": message[:500],
                        "duration_sec": 6,
                    },
                }
            ]
        if intent == "world":
            return [
                {
                    "name": "create_location",
                    "args": {"name": f"{title} Location", "description": message[:500]},
                }
            ]
        if intent == "image":
            return [{"name": "generate_image", "args": {"prompt": message[:500], "confirm": False}}]
        return [
            {
                "name": "create_suggestion",
                "args": {
                    "suggestion_type": "BUILD_PLAN",
                    "title": "Build opening package",
                    "body": (
                        "Accept to create: 1) a lead character, 2) an opening scene, "
                        "3) an establishing shot — based on your project idea."
                    ),
                    "payload": {"action": "build_opening"},
                },
            }
        ]

    async def apply_suggestion(
        self,
        owner: User,
        project_id: str,
        suggestion_id: str,
        *,
        action: str = "ACCEPT",
    ) -> dict[str, Any]:
        """Accept/apply a suggestion and actually create project content."""
        project = await self.projects.get_owned(owner, project_id)
        result = await self.db.execute(
            select(CreativeSuggestion).where(
                CreativeSuggestion.id == suggestion_id,
                CreativeSuggestion.project_id == project_id,
            )
        )
        sug = result.scalar_one_or_none()
        if not sug:
            from fastapi import HTTPException

            raise HTTPException(status_code=404, detail="Suggestion not found")

        action_u = action.upper()
        if action_u == "REJECT":
            sug.status = "REJECTED"
            await self.db.commit()
            await self.db.refresh(sug)
            return {
                "reply": f"Rejected: {sug.title}. Tell me a different direction.",
                "blocks": [],
                "suggestion": {
                    "id": sug.id,
                    "status": sug.status,
                    "title": sug.title,
                },
            }
        if action_u == "MODIFY":
            sug.status = "MODIFIED"
            await self.db.commit()
            await self.db.refresh(sug)
            return {
                "reply": f"Okay — how should we change “{sug.title}”?",
                "blocks": [],
                "suggestion": {
                    "id": sug.id,
                    "status": sug.status,
                    "title": sug.title,
                },
            }
        if action_u == "UNDO":
            payload = sug.payload or {}
            if str(payload.get("action") or sug.suggestion_type).upper() in ("TIMELINE_EDIT",):
                result_undo = await self.timeline_talk.undo_ops(owner, project_id, payload.get("undo") or [])
                sug.status = "MODIFIED"
                await self.db.commit()
                return {
                    "reply": "Timeline edit undone.",
                    "blocks": [],
                    "suggestion": {"id": sug.id, "status": sug.status, "title": sug.title},
                    "created": ["timeline_undo"],
                    "undo": result_undo,
                }
            return {
                "reply": "Nothing to undo on this suggestion.",
                "blocks": [],
                "suggestion": {"id": sug.id, "status": sug.status, "title": sug.title},
            }

        sug.status = "APPLIED" if action_u == "APPLY" else "ACCEPTED"
        await self.db.commit()
        return await self._build_from_suggestion(owner, project_id, sug, project)

    async def apply_latest_pending(self, owner: User, project_id: str) -> dict[str, Any] | None:
        result = await self.db.execute(
            select(CreativeSuggestion)
            .where(
                CreativeSuggestion.project_id == project_id,
                CreativeSuggestion.status == "PENDING",
            )
            .order_by(CreativeSuggestion.created_at.desc())
            .limit(1)
        )
        sug = result.scalar_one_or_none()
        if not sug:
            return None
        return await self.apply_suggestion(owner, project_id, sug.id, action="ACCEPT")

    async def _build_from_suggestion(
        self, owner: User, project_id: str, sug: CreativeSuggestion, project
    ) -> dict[str, Any]:
        payload = sug.payload or {}
        planned = str(payload.get("action") or sug.suggestion_type or "build_opening").upper()
        blocks: list[dict[str, Any]] = []
        created: list[str] = []

        characters = await self.characters.list(owner, project_id)
        scenes = await self.screenplay.list_scenes(owner, project_id)
        story = await self.story.get_or_create_main_story(owner, project_id)
        seed = (story.premise or project.premise or project.logline or project.title or "").strip()

        if planned in ("DIRECT_SCENE", "MAKE_CINEMATIC"):
            scene_data = payload.get("scene") or {}
            scene_id = payload.get("scene_id")
            if not scene_id:
                scene = await self.screenplay.create_scene(
                    owner,
                    project_id,
                    {
                        "title": scene_data.get("title") or "Cinematic scene",
                        "description": scene_data.get("description") or sug.body[:600],
                        "time_of_day": scene_data.get("time_of_day") or "NIGHT",
                        "purpose": scene_data.get("purpose") or "Cinematic coverage",
                        "visual_direction": scene_data.get("visual_direction"),
                        "character_ids": scene_data.get("character_ids") or [],
                        "location_id": scene_data.get("location_id"),
                    },
                )
                scene_id = scene.id
                blocks.append(
                    {
                        "type": "SCENE",
                        "scene_id": scene.id,
                        "title": scene.title,
                        "actions": ["OPEN_IN_STUDIO", "ASK_AI"],
                    }
                )
                created.append(f"scene:{scene.title}")
            existing = await self.screenplay.list_shots(owner, project_id)
            start_n = len(existing)
            for i, spec in enumerate(payload.get("shots") or []):
                shot = await self.screenplay.create_shot(
                    owner,
                    project_id,
                    {
                        "title": spec.get("title") or f"Shot {start_n + i + 1}",
                        "scene_id": scene_id,
                        "number": start_n + i + 1,
                        "description": spec.get("description"),
                        "shot_size": spec.get("shot_size") or "MEDIUM",
                        "camera_movement": spec.get("camera_movement") or "STATIC",
                        "lens": spec.get("lens"),
                        "duration_sec": spec.get("duration_sec") or 5,
                        "lighting": spec.get("lighting"),
                        "mood": spec.get("mood"),
                        "visual_prompt": spec.get("visual_prompt"),
                        "sort_order": start_n + i,
                    },
                )
                blocks.append(
                    {
                        "type": "SHOT",
                        "shot_id": shot.id,
                        "title": shot.title,
                        "shot_size": shot.shot_size,
                        "camera_movement": shot.camera_movement,
                        "visual_prompt": shot.visual_prompt,
                        "actions": ["GENERATE_IMAGE", "OPEN_IN_STUDIO"],
                    }
                )
                created.append(f"shot:{shot.title}")
            reply = (
                f"Accepted “{sug.title}”. Created {len(payload.get('shots') or [])} shots in Studio. "
                "Generate 3 frames per shot and lock one — this did not lock canon frames."
            )
            return {
                "reply": reply,
                "blocks": blocks,
                "suggestion": {"id": sug.id, "status": sug.status, "title": sug.title},
                "created": created,
            }

        if planned in ("STORY_DOCTOR",):
            for issue in payload.get("issues") or []:
                apply = issue.get("apply")
                if not apply:
                    continue
                if apply.get("story"):
                    await self.story.update_story(owner, project_id, apply["story"])
                    created.append(issue.get("code") or "story_fix")
                if apply.get("character") and apply.get("character_id"):
                    await self.characters.update(owner, project_id, apply["character_id"], apply["character"])
                    created.append(issue.get("code") or "character_fix")
            reply = (
                f"Applied Story Doctor copy fixes ({len(created)}). "
                "Looks and frames were not changed."
            )
            return {
                "reply": reply,
                "blocks": blocks,
                "suggestion": {"id": sug.id, "status": sug.status, "title": sug.title},
                "created": created,
            }

        if planned in ("TIMELINE_EDIT",):
            result_ops = await self.timeline_talk.apply_ops(owner, project_id, payload.get("ops") or [])
            created.append("timeline_edit")
            return {
                "reply": f"Applied timeline edit. Use Undo on this card if it was wrong. {sug.body}",
                "blocks": [
                    {
                        "type": "SUGGESTION",
                        "suggestion_id": sug.id,
                        "title": "Undo timeline edit",
                        "body": "Restore the previous clip/track state.",
                        "actions": ["UNDO"],
                    }
                ],
                "suggestion": {"id": sug.id, "status": sug.status, "title": sug.title},
                "created": created,
                "applied": result_ops,
            }

        if planned in ("CREATE_LOCATION",):
            loc = await self.locations.create(owner, project_id, payload.get("args") or {})
            blocks.append({"type": "LOCATION", "location_id": loc.id, "name": loc.name})
            created.append(f"location:{loc.name}")
            reply = f"Accepted “{sug.title}”. Location {loc.name} is now in Canon."
            return {
                "reply": reply,
                "blocks": blocks,
                "suggestion": {"id": sug.id, "status": sug.status, "title": sug.title},
                "created": created,
            }
        if planned in ("UPDATE_CHARACTER",):
            cid = payload.get("character_id")
            if cid:
                ch = await self.characters.update(owner, project_id, cid, payload.get("args") or {})
                blocks.append(
                    {
                        "type": "CHARACTER",
                        "character_id": ch.id,
                        "name": ch.name,
                        "actions": ["OPEN_IN_STUDIO"],
                    }
                )
                created.append(f"character:{ch.name}")
            reply = f"Accepted “{sug.title}”. Character canon updated."
            return {
                "reply": reply,
                "blocks": blocks,
                "suggestion": {"id": sug.id, "status": sug.status, "title": sug.title},
                "created": created,
            }
        if planned in ("UPDATE_STORY",):
            story = await self.story.update_story(owner, project_id, payload.get("args") or {})
            blocks.append(
                {"type": "STORY", "story_id": story.id, "title": story.title, "logline": story.logline}
            )
            created.append("story")
            reply = f"Accepted “{sug.title}”. Story canon updated."
            return {
                "reply": reply,
                "blocks": blocks,
                "suggestion": {"id": sug.id, "status": sug.status, "title": sug.title},
                "created": created,
            }

        if planned in ("GENERATE_MUSIC", "MUSIC"):
            await self.cost.charge(
                owner,
                credits=self.settings.music_credit_cost,
                operation="generate_music",
                provider=self.providers.music.name,
                project_id=project_id,
                confirm_expensive=True,
            )
            audio = self.providers.music.generate_music(payload.get("prompt") or seed or project.title)
            asset = await self.assets.create_from_bytes(
                owner,
                project_id,
                asset_type="MUSIC",
                data=audio.data,
                mime_type=audio.mime_type,
                prompt=payload.get("prompt") or seed,
                provider=self.providers.music.name,
                duration_sec=audio.duration_sec,
            )
            blocks.append(
                {
                    "type": "MUSIC",
                    "asset_id": asset.id,
                    "url": asset.url,
                    "actions": ["OPEN_IN_STUDIO"],
                }
            )
            created.append("music")
        elif planned in ("GENERATE_VOICE", "VOICE", "AUDIO"):
            await self.cost.charge(
                owner,
                credits=self.settings.voice_credit_cost,
                operation="generate_voice",
                provider=self.providers.voice.name,
                project_id=project_id,
                confirm_expensive=True,
            )
            text = payload.get("text") or story.logline or project.logline or project.title
            audio = self.providers.voice.generate_voice(str(text))
            asset = await self.assets.create_from_bytes(
                owner,
                project_id,
                asset_type="VOICE",
                data=audio.data,
                mime_type=audio.mime_type,
                prompt=str(text)[:200],
                provider=self.providers.voice.name,
                duration_sec=audio.duration_sec,
            )
            blocks.append(
                {
                    "type": "AUDIO",
                    "asset_id": asset.id,
                    "url": asset.url,
                    "actions": ["OPEN_IN_STUDIO"],
                }
            )
            created.append("voice")
        else:
            if not (story.premise and story.logline):
                res = await self._execute_tool(
                    owner,
                    project_id,
                    {
                        "name": "update_story",
                        "args": {
                            "premise": seed or f"A dark fantasy tale: {project.title}",
                            "logline": project.logline or seed or project.title,
                            "tone": project.tone or "dark, mythic, tense",
                            "theme": project.theme or "Power, grief, and the cost of truth",
                            "conflict": project.conflict
                            or "The heir must confront the conspiracy that killed the king",
                            "stakes": project.stakes
                            or "The kingdom — and the prince's soul — hang in the balance",
                        },
                    },
                    confirm_expensive=True,
                )
                if res.get("block"):
                    blocks.append(res["block"])
                created.append("story")

            if not characters:
                name = "Prince Kael" if re.search(r"prince", seed + (project.title or ""), re.I) else "Kael"
                res = await self._execute_tool(
                    owner,
                    project_id,
                    {
                        "name": "create_character",
                        "args": {
                            "name": name,
                            "age": "19",
                            "personality": "Reserved, observant, burning with quiet rage",
                            "motivation": "Uncover the truth behind his father's death",
                            "goal": "Reclaim the throne without becoming what destroyed his family",
                            "fear": "That justice and revenge are the same path",
                            "background": seed[:500] or f"Lead of {project.title}",
                            "appearance": "Young royal with travel-worn cloak, sharp eyes",
                            "arc": "From sheltered heir to reluctant avenger",
                        },
                    },
                    confirm_expensive=True,
                )
                if res.get("block"):
                    blocks.append(res["block"])
                created.append(f"character:{name}")

            if not scenes:
                res = await self._execute_tool(
                    owner,
                    project_id,
                    {
                        "name": "create_scene",
                        "args": {
                            "title": "Opening — The Hollow Throne",
                            "number": 1,
                            "time_of_day": "NIGHT",
                            "description": seed[:400]
                            or "Rain over the abandoned palace. A young royal returns to empty halls.",
                            "purpose": "Establish tone, world, and the wound that drives the story",
                            "visual_direction": "Slow wide push into candlelit corridors; no dialogue yet",
                        },
                    },
                    confirm_expensive=True,
                )
                if res.get("block"):
                    blocks.append(res["block"])
                created.append("scene")

            shots = await self.screenplay.list_shots(owner, project_id)
            if not shots:
                scene_list = await self.screenplay.list_scenes(owner, project_id)
                scene_id = scene_list[0].id if scene_list else None
                res = await self._execute_tool(
                    owner,
                    project_id,
                    {
                        "name": "create_shot",
                        "args": {
                            "title": "Establishing — Palace in fog",
                            "scene_id": scene_id,
                            "number": 1,
                            "shot_size": "WIDE",
                            "camera_movement": "DOLLY",
                            "duration_sec": 6,
                            "mood": "Ominous, mournful",
                            "lighting": "Moonlight through broken stained glass",
                            "visual_prompt": (
                                f"Cinematic wide shot of a dark fantasy palace at night, fog, "
                                f"related to: {seed[:200] or project.title}"
                            ),
                            "description": "Slow dolly toward the palace gates",
                        },
                    },
                    confirm_expensive=True,
                )
                if res.get("block"):
                    blocks.append(res["block"])
                created.append("shot")

        summary = ", ".join(created) if created else "nothing new (already existed)"
        reply = (
            f"Accepted “{sug.title}”. Created: {summary}. "
            f"Check Characters / Studio, or tell me what to refine next."
        )
        return {
            "reply": reply,
            "blocks": blocks,
            "suggestion": {"id": sug.id, "status": sug.status, "title": sug.title},
            "created": created,
        }

    async def _locked_suggestion(
        self,
        project_id: str,
        *,
        lock: str,
        title: str,
        body: str,
        payload: dict[str, Any],
    ) -> dict[str, Any]:
        sug = CreativeSuggestion(
            project_id=project_id,
            suggestion_type="LOCKED_CANON",
            title=title,
            body=body,
            payload=payload,
            status="PENDING",
        )
        self.db.add(sug)
        await self.db.commit()
        await self.db.refresh(sug)
        await self.rag.ingest(
            project_id=project_id,
            content=f"Suggestion (locked {lock}): {title}\n{body}",
            asset_type="note",
            memory_status="SUGGESTION",
            metadata={"suggestion_id": sug.id, "lock": lock, "status": "SUGGESTION"},
        )
        return {
            "name": "create_suggestion",
            "ok": True,
            "result": {"suggestion_id": sug.id, "blocked_lock": lock},
            "block": {
                "type": "SUGGESTION",
                "suggestion_id": sug.id,
                "title": sug.title,
                "body": sug.body,
                "actions": ["ACCEPT", "REJECT", "MODIFY"],
            },
        }

    async def _execute_tool(
        self, owner: User, project_id: str, call: dict[str, Any], *, confirm_expensive: bool
    ) -> dict[str, Any]:
        name = call.get("name")
        args = call.get("args") or {}
        try:
            style = await self.canon.style_profile(owner, project_id)
            locks = locks_of(style)
            if name == "update_story":
                if locks.get("style") and any(k in args for k in ("bible",)):
                    return await self._locked_suggestion(
                        project_id,
                        lock="style",
                        title="Proposed visual-bible change",
                        body="Style is locked. Accept to apply this visual bible update, or unlock Style in Canon.",
                        payload={"action": "UPDATE_STORY", "args": args},
                    )
                story = await self.story.update_story(owner, project_id, args)
                return {
                    "name": name,
                    "ok": True,
                    "result": {"story_id": story.id},
                    "block": {"type": "STORY", "story_id": story.id, "title": story.title, "logline": story.logline},
                }
            if name == "create_character":
                existing = await self.characters.list(owner, project_id)
                match = next(
                    (c for c in existing if c.name.lower() == str(args.get("name") or "").lower()),
                    None,
                )
                if locks.get("character") and match:
                    return await self._locked_suggestion(
                        project_id,
                        lock="character",
                        title=f"Proposed change to {match.name}",
                        body="Character identity is locked. Accept to apply, or unlock Character in Canon.",
                        payload={"action": "UPDATE_CHARACTER", "character_id": match.id, "args": args},
                    )
                character = await self.characters.create(owner, project_id, args)
                return {
                    "name": name,
                    "ok": True,
                    "result": {"character_id": character.id},
                    "block": {
                        "type": "CHARACTER",
                        "character_id": character.id,
                        "name": character.name,
                        "actions": ["OPEN_IN_STUDIO", "MODIFY", "GENERATE_IMAGE"],
                    },
                }
            if name == "create_location":
                if locks.get("location"):
                    return await self._locked_suggestion(
                        project_id,
                        lock="location",
                        title="Proposed location",
                        body="Location canon is locked. Accept to add this location, or unlock Location in Canon.",
                        payload={"action": "CREATE_LOCATION", "args": args},
                    )
                location = await self.locations.create(owner, project_id, args)
                return {
                    "name": name,
                    "ok": True,
                    "result": {"location_id": location.id},
                    "block": {"type": "LOCATION", "location_id": location.id, "name": location.name},
                }
            if name == "create_world_entity":
                entity = await self.world.create(
                    owner, project_id, {"kind": args.get("kind", "OTHER"), **args}
                )
                return {"name": name, "ok": True, "result": {"world_entity_id": entity.id}}
            if name == "create_episode":
                ep = await self.screenplay.create_episode(
                    owner, project_id, title=args.get("title", "Episode"), number=args.get("number", 1)
                )
                return {"name": name, "ok": True, "result": {"episode_id": ep.id}}
            if name == "create_scene":
                scene = await self.screenplay.create_scene(owner, project_id, args)
                return {
                    "name": name,
                    "ok": True,
                    "result": {"scene_id": scene.id},
                    "block": {
                        "type": "SCENE",
                        "scene_id": scene.id,
                        "title": scene.title,
                        "actions": ["OPEN_IN_STUDIO", "CREATE_SHOT", "ASK_AI"],
                    },
                }
            if name == "create_shot":
                if locks.get("camera"):
                    if style.get("lens") and not args.get("lens"):
                        args["lens"] = style["lens"]
                    if style.get("camera_language"):
                        args["visual_prompt"] = apply_visual_bible(
                            args.get("visual_prompt") or args.get("title") or "cinematic shot",
                            style,
                        )
                shot = await self.screenplay.create_shot(owner, project_id, args)
                # Also place on timeline video track
                timeline = await self.timeline.get_or_create(owner, project_id)
                video_track = next((t for t in timeline.tracks if t.track_type == "VIDEO"), None)
                if video_track:
                    start = sum(max(0.0, (c.end_sec - c.start_sec)) for c in video_track.clips)
                    dur = float(shot.duration_sec or 6)
                    await self.timeline.add_clip(
                        owner,
                        project_id,
                        video_track.id,
                        {
                            "shot_id": shot.id,
                            "label": shot.title or f"Shot {shot.number}",
                            "start_sec": start,
                            "end_sec": start + dur,
                        },
                    )
                return {
                    "name": name,
                    "ok": True,
                    "result": {"shot_id": shot.id},
                    "block": {
                        "type": "SHOT",
                        "shot_id": shot.id,
                        "title": shot.title,
                        "shot_size": shot.shot_size,
                        "camera_movement": shot.camera_movement,
                        "actions": ["GENERATE_IMAGE", "GENERATE_VIDEO", "OPEN_IN_STUDIO"],
                    },
                }
            if name == "create_suggestion":
                sug = CreativeSuggestion(
                    project_id=project_id,
                    suggestion_type=args.get("suggestion_type", "RECOMMENDATION"),
                    title=args.get("title", "Suggestion"),
                    body=args.get("body", ""),
                    payload=args.get("payload") or {},
                    status="PENDING",
                )
                self.db.add(sug)
                await self.db.commit()
                await self.db.refresh(sug)
                await self.rag.ingest(
                    project_id=project_id,
                    content=f"Suggestion: {sug.title}\n{sug.body}",
                    asset_type="note",
                    memory_status="SUGGESTION",
                    metadata={"suggestion_id": sug.id, "status": "SUGGESTION"},
                )
                return {
                    "name": name,
                    "ok": True,
                    "result": {"suggestion_id": sug.id},
                    "block": {
                        "type": "SUGGESTION",
                        "suggestion_id": sug.id,
                        "title": sug.title,
                        "body": sug.body,
                        "actions": ["ACCEPT", "REJECT", "MODIFY"],
                    },
                }
            if name == "make_cinematic":
                sug = await self.director.propose_cinematic(
                    owner,
                    project_id,
                    scene_id=args.get("scene_id"),
                    text=args.get("text") or args.get("prompt"),
                )
                return {
                    "name": name,
                    "ok": True,
                    "result": {"suggestion_id": sug.id},
                    "block": {
                        "type": "SUGGESTION",
                        "suggestion_id": sug.id,
                        "title": sug.title,
                        "body": sug.body,
                        "actions": ["ACCEPT", "REJECT", "MODIFY", "OPEN_IN_STUDIO"],
                    },
                }
            if name == "diagnose_story":
                result = await self.doctor.diagnose(owner, project_id)
                sug = result["suggestion"]
                return {
                    "name": name,
                    "ok": True,
                    "result": {"suggestion_id": sug.id, "issues": result["issues"]},
                    "block": {
                        "type": "SUGGESTION",
                        "suggestion_id": sug.id,
                        "title": sug.title,
                        "body": sug.body,
                        "actions": ["ACCEPT", "REJECT", "MODIFY"],
                    },
                }
            if name == "check_continuity":
                report = await self.continuity.analyze(owner, project_id)
                flags = report.get("flags") or []
                body = (
                    "\n".join(f"- {f.get('message')}" for f in flags)
                    if flags
                    else "No continuity flags. Lock looks and locations as you go."
                )
                return {
                    "name": name,
                    "ok": True,
                    "result": report,
                    "block": {"type": "SUGGESTION", "title": "Continuity check", "body": body, "actions": ["OPEN_IN_STUDIO"]},
                }
            if name == "propose_timeline_edit":
                sug = await self.timeline_talk.propose(
                    owner, project_id, args.get("instruction") or args.get("text") or ""
                )
                return {
                    "name": name,
                    "ok": True,
                    "result": {"suggestion_id": sug.id},
                    "block": {
                        "type": "SUGGESTION",
                        "suggestion_id": sug.id,
                        "title": sug.title,
                        "body": sug.body,
                        "actions": ["ACCEPT", "REJECT", "UNDO"],
                    },
                }
            if name == "create_story_branch":
                version = await self.story.create_branch(
                    owner,
                    project_id,
                    label=args.get("label", "Alternate version"),
                    branch_name=args.get("branch_name", "alt"),
                )
                return {"name": name, "ok": True, "result": {"version_id": version.id}}
            if name == "generate_image":
                confirm = confirm_expensive or bool(args.get("confirm"))
                await self.cost.charge(
                    owner,
                    credits=self.settings.image_credit_cost,
                    operation="generate_image",
                    provider=self.providers.image.name,
                    project_id=project_id,
                    confirm_expensive=confirm,
                )
                prompt = apply_visual_bible(args.get("prompt") or "cinematic concept", style)
                img = self.providers.image.generate_image(prompt)
                asset = await self.assets.create_from_bytes(
                    owner,
                    project_id,
                    asset_type="IMAGE",
                    data=img.data,
                    mime_type=img.mime_type,
                    prompt=prompt,
                    provider=self.providers.image.name,
                    width=img.width,
                    height=img.height,
                )
                return {
                    "name": name,
                    "ok": True,
                    "result": {"asset_id": asset.id},
                    "block": {
                        "type": "IMAGE",
                        "asset_id": asset.id,
                        "url": asset.url,
                        "actions": ["USE_IN_PROJECT", "REGENERATE", "OPEN_IN_STUDIO"],
                    },
                }
            if name == "search_project":
                chunks = await self.rag.retrieve(
                    project_id=project_id, query=args.get("query", ""), top_k=5
                )
                return {"name": name, "ok": True, "result": {"chunks": chunks}}
            return {"name": name, "ok": False, "error": f"Unknown tool: {name}"}
        except Exception as exc:
            return {"name": name, "ok": False, "error": str(exc)}
