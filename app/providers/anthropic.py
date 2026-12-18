"""Anthropic Claude LLM adapter — uses ANTHROPIC_API_KEY, not Cursor session tokens."""

from __future__ import annotations

import hashlib

import httpx

from app.core.config import get_settings
from app.providers.base import TextResult


class AnthropicLLMProvider:
    name = "anthropic-claude"

    def generate_text(self, system: str, user: str, *, max_tokens: int = 2048) -> TextResult:
        settings = get_settings()
        key = (settings.anthropic_api_key or "").strip()
        if not key:
            raise RuntimeError("ANTHROPIC_API_KEY is not set")
        model = settings.anthropic_model or "claude-sonnet-4-5"
        payload = {
            "model": model,
            "max_tokens": max_tokens,
            "system": system,
            "messages": [{"role": "user", "content": user}],
        }
        with httpx.Client(timeout=90.0) as client:
            resp = client.post(
                "https://api.anthropic.com/v1/messages",
                headers={
                    "x-api-key": key,
                    "anthropic-version": "2023-06-01",
                    "content-type": "application/json",
                },
                json=payload,
            )
            resp.raise_for_status()
            data = resp.json()
        parts = data.get("content") or []
        text = "".join(p.get("text") or "" for p in parts if isinstance(p, dict))
        usage = data.get("usage") or {}
        return TextResult(
            text=text.strip(),
            model=data.get("model") or model,
            tokens_in=int(usage.get("input_tokens") or 0),
            tokens_out=int(usage.get("output_tokens") or 0),
            raw={"id": data.get("id"), "stop_reason": data.get("stop_reason")},
        )

    def embed_text(self, text: str, dimensions: int = 1024) -> list[float]:
        # Claude Messages API has no embeddings; keep local hash embeddings for RAG.
        seed = int(hashlib.md5(text.encode()).hexdigest()[:8], 16)
        return [((seed * (i + 1)) % 1000) / 1000.0 for i in range(dimensions)]
