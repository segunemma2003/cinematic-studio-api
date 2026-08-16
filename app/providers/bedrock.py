"""Bedrock adapters wrapping the existing BedrockClient."""

from __future__ import annotations

from typing import Any

from app.providers.base import ImageResult, TextResult, VideoJobResult
from app.services.bedrock_client import BedrockClient


class BedrockLLMProvider:
    name = "bedrock-llm"

    def __init__(self, client: BedrockClient | None = None):
        self.client = client or BedrockClient()

    def generate_text(self, system: str, user: str, *, max_tokens: int = 2048) -> TextResult:
        text = self.client.generate_text(system, user, max_tokens=max_tokens)
        return TextResult(
            text=text,
            model=self.client.settings.bedrock_text_model_id,
            tokens_in=len(user) // 4,
            tokens_out=len(text) // 4,
        )

    def embed_text(self, text: str, dimensions: int = 1024) -> list[float]:
        return self.client.embed_text(text, dimensions=dimensions)


class BedrockImageProvider:
    name = "bedrock-image"

    def __init__(self, client: BedrockClient | None = None):
        self.client = client or BedrockClient()

    def generate_image(self, prompt: str, *, width: int = 1280, height: int = 720) -> ImageResult:
        data = self.client.generate_image(prompt, width=width, height=height)
        return ImageResult(
            data=data,
            mime_type="image/png",
            width=width,
            height=height,
            model=self.client.settings.bedrock_image_model_id,
        )


class BedrockVideoProvider:
    name = "bedrock-video"

    def __init__(self, client: BedrockClient | None = None):
        self.client = client or BedrockClient()

    def start_video_job(self, *, shots: list[dict[str, Any]], output_uri: str) -> VideoJobResult:
        arn = self.client.start_video_job(shots=shots, output_s3_uri=output_uri)
        return VideoJobResult(provider_job_id=arn, status="PROCESSING", output_uri=output_uri)

    def get_video_job(self, provider_job_id: str) -> VideoJobResult:
        status = self.client.get_async_invoke(provider_job_id)
        uri = (
            ((status.get("outputDataConfig") or {}).get("s3OutputDataConfig") or {}).get("s3Uri")
            or None
        )
        raw_status = (status.get("status") or "Completed").upper()
        mapped = "COMPLETED" if raw_status in ("COMPLETED", "SUCCEEDED") else raw_status
        return VideoJobResult(
            provider_job_id=provider_job_id,
            status=mapped,
            output_uri=uri,
            raw=status,
        )
