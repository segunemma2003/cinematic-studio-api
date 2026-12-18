"""Provider registry — selects mock vs live adapters from settings."""

from __future__ import annotations

from functools import lru_cache

from app.core.config import get_settings
from app.providers.base import (
    ImageProvider,
    LLMProvider,
    MusicProvider,
    PublishingProvider,
    SFXProvider,
    VideoProvider,
    VoiceProvider,
)
from app.providers.mock import (
    MockImageProvider,
    MockLLMProvider,
    MockMusicProvider,
    MockPublishingProvider,
    MockSFXProvider,
    MockVideoProvider,
    MockVoiceProvider,
)


class ProviderRegistry:
    def __init__(self):
        settings = get_settings()
        prefer_live = bool(settings.aws_access_key_id and settings.aws_secret_access_key) or settings.prefer_live_providers
        llm_choice = (settings.llm_provider or "mock").lower()
        has_claude = bool((settings.anthropic_api_key or "").strip())
        if llm_choice in ("auto",):
            llm_choice = "anthropic" if has_claude else "mock"

        # Chat/director: Claude when keyed; images/video stay mock unless Bedrock is live.
        if llm_choice in ("anthropic", "claude") and has_claude:
            from app.providers.anthropic import AnthropicLLMProvider

            self.llm: LLMProvider = AnthropicLLMProvider()
        elif prefer_live and llm_choice == "bedrock":
            from app.providers.bedrock import BedrockLLMProvider

            self.llm: LLMProvider = BedrockLLMProvider()
        else:
            self.llm = MockLLMProvider()

        has_replicate = bool((settings.replicate_api_token or "").strip())
        if has_replicate:
            from app.providers.replicate import ReplicateImageProvider, ReplicateVideoProvider

            self.image: ImageProvider = ReplicateImageProvider()
            self.video: VideoProvider = ReplicateVideoProvider()
        elif prefer_live and llm_choice == "bedrock":
            from app.providers.bedrock import BedrockImageProvider, BedrockVideoProvider

            self.image = BedrockImageProvider()
            self.video = BedrockVideoProvider()
        else:
            self.image = MockImageProvider()
            self.video = MockVideoProvider()

        # Voice/music/sfx: mock until credentials configured
        self.voice: VoiceProvider = MockVoiceProvider()
        self.music: MusicProvider = MockMusicProvider()
        self.sfx: SFXProvider = MockSFXProvider()

        self.publishers: dict[str, PublishingProvider] = {
            "YOUTUBE": MockPublishingProvider("YOUTUBE"),
            "TIKTOK": MockPublishingProvider("TIKTOK"),
            "INSTAGRAM": MockPublishingProvider("INSTAGRAM"),
            "OTHER": MockPublishingProvider("OTHER"),
        }

    def publisher(self, platform: str) -> PublishingProvider:
        return self.publishers.get(platform.upper(), self.publishers["OTHER"])


@lru_cache
def get_providers() -> ProviderRegistry:
    return ProviderRegistry()
