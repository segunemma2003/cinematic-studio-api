from __future__ import annotations

import re
from typing import Any, Optional
from uuid import uuid4

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import ChunkAssetType, ProjectChunk
from app.providers.registry import get_providers
from app.services.bedrock_client import BedrockClient


def _chunk_text(content: str, max_chars: int = 1200, overlap: int = 150) -> list[str]:
    content = content.strip()
    if not content:
        return []
    if len(content) <= max_chars:
        return [content]
    chunks: list[str] = []
    start = 0
    while start < len(content):
        end = min(len(content), start + max_chars)
        # Prefer breaking on paragraph/sentence
        window = content[start:end]
        split_at = max(window.rfind("\n\n"), window.rfind(". "), window.rfind("\n"))
        if split_at > max_chars * 0.4:
            end = start + split_at + 1
        chunks.append(content[start:end].strip())
        start = max(end - overlap, end)
    return [c for c in chunks if c]


class RagService:
    def __init__(self, db: AsyncSession, bedrock: Optional[BedrockClient] = None):
        self.db = db
        # Prefer provider registry; keep bedrock arg for backward-compatible injection in tests
        self._embedder = bedrock or get_providers().llm

    def _embed(self, text: str) -> list[float]:
        return self._embedder.embed_text(text)

    async def ingest(
        self,
        *,
        project_id: str,
        content: str,
        asset_type: str = ChunkAssetType.NOTE.value,
        source_artifact_id: Optional[str] = None,
        metadata: Optional[dict[str, Any]] = None,
        memory_status: Optional[str] = None,
    ) -> list[str]:
        metadata = metadata or {}
        status = (memory_status or metadata.get("status") or "CANON").upper()
        pieces = _chunk_text(content)
        ids: list[str] = []
        for piece in pieces:
            embedding = self._embed(piece)
            chunk = ProjectChunk(
                id=str(uuid4()),
                project_id=project_id,
                asset_type=asset_type,
                source_artifact_id=source_artifact_id,
                content=piece,
                memory_status=status,
                metadata_json=metadata,
                embedding=embedding,
            )
            self.db.add(chunk)
            ids.append(chunk.id)
        await self.db.commit()
        return ids

    async def retrieve(
        self,
        *,
        project_id: str,
        query: str,
        top_k: int = 6,
        asset_types: Optional[list[str]] = None,
        memory_statuses: Optional[list[str]] = None,
        include_suggestions: bool = False,
    ) -> list[dict[str, Any]]:
        # Token-overlap retrieval (works without pgvector). Vector path optional later.
        q = select(ProjectChunk).where(ProjectChunk.project_id == project_id)
        if asset_types:
            q = q.where(ProjectChunk.asset_type.in_(asset_types))
        statuses = memory_statuses
        if not statuses:
            statuses = ["CANON", "PROPOSED"]
            if include_suggestions:
                statuses = [*statuses, "SUGGESTION"]
        q = q.where(ProjectChunk.memory_status.in_(statuses))
        q = q.order_by(ProjectChunk.created_at.desc()).limit(max(top_k * 5, 30))
        result = await self.db.execute(q)
        chunks = result.scalars().all()
        query_tokens = set(re.findall(r"[a-z0-9]+", query.lower()))
        scored = []
        for c in chunks:
            tokens = set(re.findall(r"[a-z0-9]+", c.content.lower()))
            score = len(query_tokens & tokens) / max(len(query_tokens), 1)
            if (c.memory_status or "").upper() == "CANON":
                score += 0.15
            scored.append((score, c))
        scored.sort(key=lambda x: x[0], reverse=True)
        return [
            {
                "id": c.id,
                "asset_type": c.asset_type,
                "content": c.content,
                "metadata": c.metadata_json or {},
                "source_artifact_id": c.source_artifact_id,
                "memory_status": c.memory_status,
                "score": score,
            }
            for score, c in scored[:top_k]
        ]

    async def write_back_artifact(
        self,
        *,
        project_id: str,
        artifact_id: str,
        artifact_type: str,
        title: Optional[str],
        content: dict[str, Any],
    ) -> list[str]:
        text_blob = content.get("text") or content.get("markdown") or ""
        if not text_blob and content:
            import json

            text_blob = json.dumps(content, indent=2)[:12000]
        asset_type = {
            "character": ChunkAssetType.CHARACTER.value,
            "location": ChunkAssetType.LOCATION.value,
            "style_bible": ChunkAssetType.STYLE.value,
            "screenplay": ChunkAssetType.SCRIPT.value,
            "outline": ChunkAssetType.SCENE.value,
            "shot_list": ChunkAssetType.SCENE.value,
        }.get(artifact_type, ChunkAssetType.NOTE.value)
        return await self.ingest(
            project_id=project_id,
            content=f"{title or artifact_type}\n\n{text_blob}",
            asset_type=asset_type,
            source_artifact_id=artifact_id,
            metadata={"artifact_type": artifact_type},
        )

    @staticmethod
    def format_context(chunks: list[dict[str, Any]]) -> str:
        if not chunks:
            return "(No project memory retrieved.)"
        blocks = []
        for i, c in enumerate(chunks, 1):
            blocks.append(f"[{i}] ({c['asset_type']}) {c['content']}")
        return "\n\n".join(blocks)
