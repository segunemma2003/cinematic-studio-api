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

        if prefer_live and settings.llm_provider == "bedrock":
            from app.providers.bedrock import BedrockImageProvider, BedrockLLMProvider, BedrockVideoProvider

            self.llm: LLMProvider = BedrockLLMProvider()
            self.image: ImageProvider = BedrockImageProvider()
            self.video: VideoProvider = BedrockVideoProvider()
        else:
            self.llm = MockLLMProvider()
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
