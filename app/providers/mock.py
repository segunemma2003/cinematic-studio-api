"""Mock providers — visible local media without live credentials."""

from __future__ import annotations

import hashlib
import io
import json
from typing import Any

from PIL import Image, ImageDraw, ImageFont

from app.providers.base import (
    AudioResult,
    ImageResult,
    TextResult,
    VideoJobResult,
)

_AUDIO = b"ID3\x03\x00\x00\x00\x00\x00\x00MOCKAUDIO"

PALETTES = [
    ((18, 22, 40), (232, 185, 35), (245, 214, 170)),
    ((28, 10, 36), (120, 210, 255), (255, 186, 150)),
    ((8, 32, 24), (80, 230, 160), (255, 236, 190)),
    ((36, 12, 12), (255, 96, 80), (255, 214, 170)),
    ((12, 24, 48), (255, 170, 60), (230, 230, 245)),
]


def _font(size: int) -> ImageFont.ImageFont:
    for name in ("DejaVuSans-Bold.ttf", "Arial.ttf", "Helvetica.ttc"):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default()


def _draw_still(prompt: str, width: int, height: int, *, label: str, frame: int = 0) -> Image.Image:
    seed = abs(hash(prompt))
    bg, accent, skin = PALETTES[seed % len(PALETTES)]
    img = Image.new("RGB", (width, height), bg)
    draw = ImageDraw.Draw(img)
    bar = max(28, height // 10)
    draw.rectangle([0, 0, width, bar], fill=(8, 8, 10))
    draw.rectangle([0, height - bar, width, height], fill=(8, 8, 10))
    band_x = (frame * width // 8 + (seed % 40)) % max(width, 1)
    draw.rectangle(
        [band_x, bar, band_x + max(width // 6, 40), height - bar],
        fill=tuple(min(255, c + 40) for c in bg),
    )
    cx, cy = width // 2, height // 2 + 10
    head_r = max(28, height // 9)
    draw.ellipse([cx - head_r, cy - head_r * 2, cx + head_r, cy], fill=skin, outline=accent, width=3)
    draw.rounded_rectangle(
        [cx - head_r, cy - 8, cx + head_r, height - bar - 16],
        radius=18,
        fill=accent,
    )
    title = (prompt or "cinematic still").strip().replace("\n", " ")[:42]
    draw.text((16, 8), label, fill=accent, font=_font(max(14, bar // 2)))
    draw.text((16, height - bar + 6), title, fill=(240, 240, 240), font=_font(max(12, bar // 2 - 4)))
    return img


def _png_bytes(image: Image.Image) -> bytes:
    buf = io.BytesIO()
    image.save(buf, format="PNG")
    return buf.getvalue()


def _gif_bytes(prompt: str, width: int = 640, height: int = 360) -> bytes:
    frames = [_draw_still(prompt, width, height, label="VIDEO", frame=i) for i in range(8)]
    buf = io.BytesIO()
    frames[0].save(
        buf,
        format="GIF",
        save_all=True,
        append_images=frames[1:],
        duration=140,
        loop=0,
    )
    return buf.getvalue()


class MockLLMProvider:
    name = "mock-llm"

    def generate_text(self, system: str, user: str, *, max_tokens: int = 2048) -> TextResult:
        wants_json = ("Return JSON" in user) or ("return json" in user.lower()) or ('{"' in user and "JSON" in system)
        if wants_json and "TOOLS" not in system:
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
                "I understand. Let's develop this further.\n\n"
                "I recommend clarifying the central conflict and locking one character as canon next.\n\n"
                f"(Mock creative director — responding to: {user[:280]})"
            )
        return TextResult(text=text, model=self.name, tokens_in=len(user) // 4, tokens_out=len(text) // 4)

    def embed_text(self, text: str, dimensions: int = 1024) -> list[float]:
        seed = int(hashlib.md5(text.encode()).hexdigest()[:8], 16)
        return [((seed * (i + 1)) % 1000) / 1000.0 for i in range(dimensions)]


class MockImageProvider:
    name = "mock-image"

    def generate_image(self, prompt: str, *, width: int = 1280, height: int = 720) -> ImageResult:
        w = min(max(width, 320), 960)
        ht = min(max(height, 180), 540)
        img = _draw_still(prompt, w, ht, label="STILL")
        return ImageResult(
            data=_png_bytes(img),
            mime_type="image/png",
            width=w,
            height=ht,
            provider_id=f"mock-img-{abs(hash(prompt)) % 10**8}",
            model=self.name,
        )


class MockVideoProvider:
    name = "mock-video"

    def generate_preview(self, prompt: str, *, width: int = 640, height: int = 360) -> ImageResult:
        data = _gif_bytes(prompt, width, height)
        return ImageResult(
            data=data,
            mime_type="image/gif",
            width=width,
            height=height,
            provider_id=f"mock-clip-{abs(hash(prompt)) % 10**8}",
            model=self.name,
        )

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
