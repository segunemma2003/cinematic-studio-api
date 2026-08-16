"""Mock providers — full local functionality without external credentials."""

from __future__ import annotations

import base64
import hashlib
import json
from typing import Any

from app.providers.base import (
    AudioResult,
    ImageResult,
    TextResult,
    VideoJobResult,
)

# 1x1 PNG
_PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="
)
# Minimal silent-ish MPEG frame placeholder (tiny bytes)
_AUDIO = b"ID3\x03\x00\x00\x00\x00\x00\x00MOCKAUDIO"


class MockLLMProvider:
    name = "mock-llm"

    def generate_text(self, system: str, user: str, *, max_tokens: int = 2048) -> TextResult:
        # Structured creative mock when JSON is requested
        if "JSON" in system.upper() or "json" in user.lower():
            text = json.dumps(
                {
                    "title": "Mock Outline",
                    "beats": [
                        {"name": "Setup", "description": "Establish world and prince", "duration_hint_sec": 8},
                        {"name": "Discovery", "description": "Father's murder revealed", "duration_hint_sec": 10},
                        {"name": "Climax", "description": "Confrontation in the palace", "duration_hint_sec": 12},
                        {"name": "Resolution", "description": "Prince claims destiny", "duration_hint_sec": 8},
                    ],
                    "text": "Mock structured response for offline development.",
                }
            )
        else:
            text = (
                f"[mock creative director]\n\n"
                f"I understand your direction. Based on the project context:\n\n"
                f"{user[:500]}\n\n"
                f"Recommendation: deepen the emotional stakes, keep visual continuity with the story bible, "
                f"and treat expensive video generation as a confirmed step.\n\n"
                f"(Running in mock mode — set provider credentials to use live models.)"
            )
        return TextResult(text=text, model=self.name, tokens_in=len(user) // 4, tokens_out=len(text) // 4)

    def embed_text(self, text: str, dimensions: int = 1024) -> list[float]:
        seed = int(hashlib.md5(text.encode()).hexdigest()[:8], 16)
        return [((seed * (i + 1)) % 1000) / 1000.0 for i in range(dimensions)]


class MockImageProvider:
    name = "mock-image"

    def generate_image(self, prompt: str, *, width: int = 1280, height: int = 720) -> ImageResult:
        return ImageResult(
            data=_PNG,
            mime_type="image/png",
            width=width,
            height=height,
            provider_id=f"mock-img-{abs(hash(prompt)) % 10**8}",
            model=self.name,
        )


class MockVideoProvider:
    name = "mock-video"

    def start_video_job(self, *, shots: list[dict[str, Any]], output_uri: str) -> VideoJobResult:
        job_id = f"mock-video-{abs(hash(str(shots))) % 10**8}"
        return VideoJobResult(
            provider_job_id=job_id,
            status="COMPLETED",
            output_uri=f"{output_uri.rstrip('/')}/mock-output.mp4",
            raw={"shots": len(shots)},
        )

    def get_video_job(self, provider_job_id: str) -> VideoJobResult:
        return VideoJobResult(
            provider_job_id=provider_job_id,
            status="COMPLETED",
            output_uri="s3://mock/video/mock-output.mp4",
        )


class MockVoiceProvider:
    name = "mock-voice"

    def generate_voice(self, text: str, *, voice: str = "default") -> AudioResult:
        return AudioResult(
            data=_AUDIO,
            mime_type="audio/mpeg",
            duration_sec=max(1.0, len(text.split()) * 0.35),
            provider_id=f"mock-voice-{abs(hash(text)) % 10**8}",
            model=f"{self.name}:{voice}",
        )


class MockMusicProvider:
    name = "mock-music"

    def generate_music(self, prompt: str, *, duration_sec: float = 30) -> AudioResult:
        return AudioResult(
            data=_AUDIO,
            mime_type="audio/mpeg",
            duration_sec=duration_sec,
            provider_id=f"mock-music-{abs(hash(prompt)) % 10**8}",
            model=self.name,
        )


class MockSFXProvider:
    name = "mock-sfx"

    def generate_sfx(self, prompt: str, *, duration_sec: float = 3) -> AudioResult:
        return AudioResult(
            data=_AUDIO,
            mime_type="audio/mpeg",
            duration_sec=duration_sec,
            provider_id=f"mock-sfx-{abs(hash(prompt)) % 10**8}",
            model=self.name,
        )


class MockPublishingProvider:
    name = "mock-publish"
    platform = "OTHER"

    def __init__(self, platform: str = "OTHER"):
        self.platform = platform
        self.name = f"mock-publish-{platform.lower()}"

    def publish(
        self,
        *,
        title: str,
        description: str,
        media_uri: str,
        hashtags: list[str] | None = None,
        thumbnail_uri: str | None = None,
    ) -> dict[str, Any]:
        external_id = f"mock-{self.platform.lower()}-{abs(hash(title + media_uri)) % 10**8}"
        return {
            "external_id": external_id,
            "url": f"https://example.com/{self.platform.lower()}/{external_id}",
            "status": "PUBLISHED",
            "title": title,
            "description": description,
            "hashtags": hashtags or [],
            "thumbnail_uri": thumbnail_uri,
            "media_uri": media_uri,
        }
