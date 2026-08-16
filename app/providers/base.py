"""Provider interfaces — application code depends on these, not on Bedrock/OpenAI directly."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Optional, Protocol, runtime_checkable


@dataclass
class TextResult:
    text: str
    model: str = "mock"
    tokens_in: int = 0
    tokens_out: int = 0
    raw: dict[str, Any] = field(default_factory=dict)


@dataclass
class ImageResult:
    data: bytes
    mime_type: str = "image/png"
    width: int = 1280
    height: int = 720
    provider_id: Optional[str] = None
    model: str = "mock"


@dataclass
class VideoJobResult:
    provider_job_id: str
    status: str = "COMPLETED"
    output_uri: Optional[str] = None
    raw: dict[str, Any] = field(default_factory=dict)


@dataclass
class AudioResult:
    data: bytes
    mime_type: str = "audio/mpeg"
    duration_sec: float = 3.0
    provider_id: Optional[str] = None
    model: str = "mock"


@runtime_checkable
class LLMProvider(Protocol):
    name: str

    def generate_text(self, system: str, user: str, *, max_tokens: int = 2048) -> TextResult: ...

    def embed_text(self, text: str, dimensions: int = 1024) -> list[float]: ...


@runtime_checkable
class ImageProvider(Protocol):
    name: str

    def generate_image(self, prompt: str, *, width: int = 1280, height: int = 720) -> ImageResult: ...


@runtime_checkable
class VideoProvider(Protocol):
    name: str

    def start_video_job(self, *, shots: list[dict[str, Any]], output_uri: str) -> VideoJobResult: ...

    def get_video_job(self, provider_job_id: str) -> VideoJobResult: ...


@runtime_checkable
class VoiceProvider(Protocol):
    name: str

    def generate_voice(self, text: str, *, voice: str = "default") -> AudioResult: ...


@runtime_checkable
class MusicProvider(Protocol):
    name: str

    def generate_music(self, prompt: str, *, duration_sec: float = 30) -> AudioResult: ...


@runtime_checkable
class SFXProvider(Protocol):
    name: str

    def generate_sfx(self, prompt: str, *, duration_sec: float = 3) -> AudioResult: ...


@runtime_checkable
class PublishingProvider(Protocol):
    name: str
    platform: str

    def publish(
        self,
        *,
        title: str,
        description: str,
        media_uri: str,
        hashtags: list[str] | None = None,
        thumbnail_uri: str | None = None,
    ) -> dict[str, Any]: ...
