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
from app.services.cost_service import CostService
from app.services.events import EventBus
from app.services.project_service import ProjectService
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
        chunks = await self.rag.retrieve(project_id=project.id, query=message, top_k=8)
        context = self.rag.format_context(chunks)

        # Structured project snapshot for tool decisions
        characters = await self.characters.list(owner, project_id)
        scenes = await self.screenplay.list_scenes(owner, project_id)
        story = await self.story.get_or_create_main_story(owner, project_id)

        system = (
            "You are an AI creative partner (writer, director, producer) for a cinematic studio. "
            "Chat and Studio share one project state. Be concrete. Prefer structured creative actions. "
            "When useful, emit a TOOLS JSON block with tool calls. "
            "Never invent destructive overwrites; prefer suggestions for major changes.\n"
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
            f"PROJECT MEMORY:\n{context}\n\n"
            f"USER:\n{message}"
        )
        llm = self.providers.llm.generate_text(system, user_prompt)
        reply_text, tool_calls = self._parse_tools(llm.text)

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
        m = message.lower()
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
        if any(w in m for w in ("tiktok", "short", "reel", "youtube", "publish")):
            return "social"
        if any(w in m for w in ("improve", "story", "premise", "logline", "ending")):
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
                    "suggestion_type": "RECOMMENDATION",
                    "title": "Next creative step",
                    "body": "I can develop characters, scenes, shots, or visuals — tell me which to lock as canon.",
                },
            }
        ]

    async def _execute_tool(
        self, owner: User, project_id: str, call: dict[str, Any], *, confirm_expensive: bool
    ) -> dict[str, Any]:
        name = call.get("name")
        args = call.get("args") or {}
        try:
            if name == "update_story":
                story = await self.story.update_story(owner, project_id, args)
                return {
                    "name": name,
                    "ok": True,
                    "result": {"story_id": story.id},
                    "block": {"type": "STORY", "story_id": story.id, "title": story.title, "logline": story.logline},
                }
            if name == "create_character":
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
                img = self.providers.image.generate_image(args.get("prompt", "cinematic concept"))
                asset = await self.assets.create_from_bytes(
                    owner,
                    project_id,
                    asset_type="IMAGE",
                    data=img.data,
                    mime_type=img.mime_type,
                    prompt=args.get("prompt"),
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
