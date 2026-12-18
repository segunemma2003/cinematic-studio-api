from functools import lru_cache
from typing import List

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_name: str = "Cinematic AI Studio"
    app_env: str = "local"
    debug: bool = True
    api_prefix: str = "/api/v1"

    database_url: str = "postgresql+asyncpg://postgres:postgres@localhost:5432/cinematic_studio"
    database_url_sync: str = "postgresql://postgres:postgres@localhost:5432/cinematic_studio"

    aws_region: str = "us-east-1"
    aws_access_key_id: str = ""
    aws_secret_access_key: str = ""

    s3_bucket_uploads: str = "cinematic-studio-uploads"
    s3_bucket_frames: str = "cinematic-studio-frames"
    s3_bucket_videos: str = "cinematic-studio-videos"
    s3_bucket_exports: str = "cinematic-studio-exports"

    cognito_region: str = "us-east-1"
    cognito_user_pool_id: str = ""
    cognito_app_client_id: str = ""
    cognito_issuer: str = ""

    bedrock_text_model_id: str = "amazon.nova-pro-v1:0"
    bedrock_embed_model_id: str = "amazon.titan-embed-text-v2:0"
    bedrock_image_model_id: str = "amazon.nova-canvas-v1:0"
    bedrock_video_model_id: str = "amazon.nova-reel-v1:1"

    mediaconvert_role_arn: str = ""
    mediaconvert_queue_arn: str = ""
    step_functions_state_machine_arn: str = ""

    cors_origins: str = "http://localhost:3000,http://127.0.0.1:3000"
    auth_disabled: bool = True
    dev_user_id: str = "00000000-0000-0000-0000-000000000001"
    dev_user_email: str = "dev@cinematic.studio"

    api_public_base_url: str = "http://127.0.0.1:8000"

    # Providers
    llm_provider: str = "mock"  # mock | bedrock | anthropic | claude
    anthropic_api_key: str = ""
    anthropic_model: str = "claude-sonnet-4-5"
    replicate_api_token: str = ""
    replicate_image_model: str = "black-forest-labs/flux-schnell"
    replicate_video_model: str = "minimax/video-01"
    prefer_live_providers: bool = False
    redis_url: str = "redis://localhost:6379/0"
    storage_backend: str = "local"  # local | s3 | minio
    local_storage_path: str = "/tmp/cinematic-studio-media"
    minio_endpoint: str = "http://localhost:9000"
    minio_access_key: str = "minioadmin"
    minio_secret_key: str = "minioadmin"
    ffmpeg_path: str = "ffmpeg"
    expensive_generation_confirm: bool = True
    chat_credit_cost: int = 1
    image_credit_cost: int = 5
    video_credit_cost: int = 50
    voice_credit_cost: int = 3
    music_credit_cost: int = 8

    @property
    def cors_origin_list(self) -> List[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
