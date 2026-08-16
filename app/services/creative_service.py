from __future__ import annotations

import json
import re
from typing import Any, Optional

from sqlalchemy.ext.asyncio import AsyncSession

from app.models import ArtifactType, ChatMessage, User
from app.rag.service import RagService
from app.services.bedrock_client import BedrockClient
from app.services.project_service import ProjectService


class CreativeService:
    """Idea → outline → screenplay → shot list using Bedrock Nova + RAG."""

    def __init__(self, db: AsyncSession, bedrock: Optional[BedrockClient] = None):
        self.db = db
        self.bedrock = bedrock or BedrockClient()
        self.projects = ProjectService(db)
        self.rag = RagService(db, self.bedrock)

    async def chat(self, owner: User, project_id: str, message: str, persist: bool = True) -> dict[str, Any]:
        project = await self.projects.get_owned(owner, project_id)
        chunks = await self.rag.retrieve(project_id=project.id, query=message, top_k=6)
        context = self.rag.format_context(chunks)
        system = (
            "You are a cinematic creative director for short-form films "
            "(TikTok / YouTube Shorts / Reels). Stay consistent with the project memory. "
            "Be concrete about visual storytelling, pacing, and platform constraints."
        )
        user_prompt = (
            f"Project: {project.title}\nGenre: {project.genre or 'unspecified'}\n"
            f"Platforms: {', '.join(project.platform_targets or [])}\n\n"
            f"PROJECT MEMORY:\n{context}\n\n"
            f"USER:\n{message}"
        )
        reply = self.bedrock.generate_text(system, user_prompt)
        citations = [{"chunk_id": c["id"], "asset_type": c["asset_type"], "score": c["score"]} for c in chunks]
        message_id = None
        if persist:
            self.db.add(ChatMessage(project_id=project.id, role="user", content=message))
            assistant = ChatMessage(project_id=project.id, role="assistant", content=reply, citations=citations)
            self.db.add(assistant)
            await self.db.commit()
            await self.db.refresh(assistant)
            message_id = assistant.id
            await self.rag.ingest(
                project_id=project.id,
                content=f"User: {message}\nAssistant: {reply}",
                asset_type="note",
                metadata={"source": "chat"},
            )
        return {"reply": reply, "citations": citations, "message_id": message_id}

    async def generate_outline(self, owner: User, project_id: str, prompt: Optional[str] = None) -> dict:
        project = await self.projects.get_owned(owner, project_id)
        query = prompt or project.logline or project.title
        chunks = await self.rag.retrieve(project_id=project.id, query=query, top_k=8)
        context = self.rag.format_context(chunks)
        system = "You write tight cinematic outlines for 15-60 second films. Return JSON only."
        user = (
            f"Create a beat outline for '{project.title}'.\n"
            f"Genre: {project.genre}\nExtra: {prompt or ''}\n\nMEMORY:\n{context}\n\n"
            'Return JSON: {"title":"...","beats":[{"name":"...","description":"...","duration_hint_sec":5}]}'
        )
        raw = self.bedrock.generate_text(system, user)
        content = _safe_json(raw, fallback={"title": project.title, "text": raw, "beats": []})
        if "text" not in content:
            content["text"] = raw
        from app.schemas import ArtifactCreate

        artifact = await self.projects.create_artifact(
            owner,
            project_id,
            ArtifactCreate(type=ArtifactType.OUTLINE.value, title=f"{project.title} Outline", content=content),
        )
        return {"artifact": artifact, "raw": raw}

    async def generate_screenplay(self, owner: User, project_id: str, prompt: Optional[str] = None) -> dict:
        project = await self.projects.get_owned(owner, project_id)
        chunks = await self.rag.retrieve(
            project_id=project.id,
            query=prompt or "screenplay scenes dialogue visuals",
            top_k=8,
            asset_types=["scene", "script", "character", "location", "style", "note"],
        )
        context = self.rag.format_context(chunks)
        system = (
            "You write short cinematic screenplays optimized for vertical video. "
            "Keep total runtime under 60 seconds unless asked otherwise. Return JSON only."
        )
        user = (
            f"Write a short screenplay for '{project.title}'.\nExtra: {prompt or ''}\n\nMEMORY:\n{context}\n\n"
            'Return JSON: {"title":"...","runtime_sec":45,"scenes":[{"slugline":"...","action":"...","dialogue":[{"character":"...","line":"..."}]}]}'
        )
        raw = self.bedrock.generate_text(system, user, max_tokens=3000)
        content = _safe_json(raw, fallback={"title": project.title, "text": raw, "scenes": []})
        if "text" not in content:
            content["text"] = raw
        from app.schemas import ArtifactCreate

        artifact = await self.projects.create_artifact(
            owner,
            project_id,
            ArtifactCreate(
                type=ArtifactType.SCREENPLAY.value,
                title=f"{project.title} Screenplay",
                content=content,
            ),
        )
        return {"artifact": artifact, "raw": raw}

    async def generate_shot_list(self, owner: User, project_id: str, prompt: Optional[str] = None) -> dict:
        project = await self.projects.get_owned(owner, project_id)
        chunks = await self.rag.retrieve(project_id=project.id, query=prompt or "shot list camera", top_k=8)
        context = self.rag.format_context(chunks)
        system = (
            "You are a DP creating a shot list for Nova Reel (6-second shot increments). "
            "Each shot needs a vivid visual prompt. Return JSON only."
        )
        user = (
            f"Create a shot list for '{project.title}' in 6-second shots for short-form video.\n"
            f"Extra: {prompt or ''}\n\nMEMORY:\n{context}\n\n"
            'Return JSON: {"shots":[{"index":1,"duration_sec":6,"camera":"...","prompt":"...","dialogue_hint":"..."}]}'
        )
        raw = self.bedrock.generate_text(system, user, max_tokens=2500)
        content = _safe_json(raw, fallback={"text": raw, "shots": []})
        if "text" not in content:
            content["text"] = raw
        from app.schemas import ArtifactCreate

        artifact = await self.projects.create_artifact(
            owner,
            project_id,
            ArtifactCreate(type=ArtifactType.SHOT_LIST.value, title=f"{project.title} Shot List", content=content),
        )
        return {"artifact": artifact, "raw": raw}


def _safe_json(raw: str, fallback: dict) -> dict:
    raw = raw.strip()
    try:
        return json.loads(raw)
    except Exception:
        match = re.search(r"\{[\s\S]*\}", raw)
        if match:
            try:
                return json.loads(match.group(0))
            except Exception:
                pass
    return fallback
