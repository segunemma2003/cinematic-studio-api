from datetime import datetime
from typing import Any, Optional

from pydantic import BaseModel, Field


class ProjectCreate(BaseModel):
    title: str = Field(min_length=1, max_length=255)
    genre: Optional[str] = None
    logline: Optional[str] = None
    platform_targets: list[str] = Field(default_factory=lambda: ["tiktok", "youtube_shorts"])
    style_profile: dict[str, Any] = Field(default_factory=dict)
    project_type: str = "ONE_OFF"
    format: str = "SHORT_FILM"
    premise: Optional[str] = None
    synopsis: Optional[str] = None
    theme: Optional[str] = None
    tone: Optional[str] = None
    audience: Optional[str] = None
    conflict: Optional[str] = None
    stakes: Optional[str] = None


class ProjectUpdate(BaseModel):
    title: Optional[str] = None
    genre: Optional[str] = None
    logline: Optional[str] = None
    platform_targets: Optional[list[str]] = None
    style_profile: Optional[dict[str, Any]] = None
    status: Optional[str] = None
    project_type: Optional[str] = None
    format: Optional[str] = None
    premise: Optional[str] = None
    synopsis: Optional[str] = None
    theme: Optional[str] = None
    tone: Optional[str] = None
    audience: Optional[str] = None
    conflict: Optional[str] = None
    stakes: Optional[str] = None


class ProjectOut(BaseModel):
    id: str
    title: str
    genre: Optional[str] = None
    logline: Optional[str] = None
    platform_targets: list[str] = Field(default_factory=list)
    style_profile: dict[str, Any] = Field(default_factory=dict)
    status: str
    project_type: str = "ONE_OFF"
    format: str = "SHORT_FILM"
    premise: Optional[str] = None
    synopsis: Optional[str] = None
    theme: Optional[str] = None
    tone: Optional[str] = None
    audience: Optional[str] = None
    conflict: Optional[str] = None
    stakes: Optional[str] = None
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class ArtifactCreate(BaseModel):
    type: str
    title: Optional[str] = None
    content: dict[str, Any] = Field(default_factory=dict)
    s3_uri: Optional[str] = None
    approved: bool = False


class ArtifactOut(BaseModel):
    id: str
    project_id: str
    type: str
    version: int
    title: Optional[str] = None
    content: dict[str, Any]
    s3_uri: Optional[str] = None
    approved: bool
    status: str = "PROPOSED"
    asset_id: Optional[str] = None
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class ChatRequest(BaseModel):
    message: str = Field(min_length=1)
    persist: bool = True
    confirm_expensive: bool = False


class ChatResponse(BaseModel):
    reply: str
    citations: list[dict[str, Any]] = Field(default_factory=list)
    message_id: Optional[str] = None
    blocks: list[dict[str, Any]] = Field(default_factory=list)
    tool_calls: list[dict[str, Any]] = Field(default_factory=list)
    intent: Optional[str] = None
    credits_remaining: Optional[int] = None


class MessageOut(BaseModel):
    id: str
    role: str
    content: str
    blocks: list[dict[str, Any]] = Field(default_factory=list)
    citations: list[dict[str, Any]] = Field(default_factory=list)
    tool_calls: list[dict[str, Any]] = Field(default_factory=list)
    created_at: datetime

    model_config = {"from_attributes": True}


class RagIngestRequest(BaseModel):
    content: str = Field(min_length=1)
    asset_type: str = "note"
    source_artifact_id: Optional[str] = None
    metadata: dict[str, Any] = Field(default_factory=dict)


class RagIngestResponse(BaseModel):
    chunk_ids: list[str]
    chunk_count: int


class GenerateRequest(BaseModel):
    prompt: Optional[str] = None
    artifact_id: Optional[str] = None
    options: dict[str, Any] = Field(default_factory=dict)
    confirm: bool = False


class JobOut(BaseModel):
    id: str
    project_id: str
    job_type: str
    status: str
    progress: int
    provider: str = "mock"
    input_payload: dict[str, Any] = Field(default_factory=dict)
    result_payload: dict[str, Any] = Field(default_factory=dict)
    error_message: Optional[str] = None
    external_job_id: Optional[str] = None
    result_asset_id: Optional[str] = None
    cost_credits: int = 0
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class ExportRequest(BaseModel):
    clip_artifact_id: Optional[str] = None
    timeline_id: Optional[str] = None
    aspect_ratios: list[str] = Field(default_factory=lambda: ["9:16", "16:9"])
    burn_captions: bool = False


class PresignUploadRequest(BaseModel):
    filename: str
    content_type: str = "application/octet-stream"
    purpose: str = "uploads"


class PresignUploadResponse(BaseModel):
    upload_url: str
    s3_uri: str
    key: str
    bucket: str


class HealthOut(BaseModel):
    status: str
    app: str
    env: str
    providers: dict[str, str] = Field(default_factory=dict)
    ffmpeg: bool = False


class StoryUpdate(BaseModel):
    title: Optional[str] = None
    idea: Optional[str] = None
    premise: Optional[str] = None
    logline: Optional[str] = None
    synopsis: Optional[str] = None
    genre: Optional[str] = None
    theme: Optional[str] = None
    tone: Optional[str] = None
    audience: Optional[str] = None
    conflict: Optional[str] = None
    stakes: Optional[str] = None
    structure: Optional[dict[str, Any]] = None
    plot: Optional[dict[str, Any]] = None
    character_arcs: Optional[dict[str, Any]] = None
    ending: Optional[str] = None
    bible: Optional[dict[str, Any]] = None


class StoryOut(BaseModel):
    id: str
    project_id: str
    title: str
    is_main: bool
    idea: Optional[str] = None
    premise: Optional[str] = None
    logline: Optional[str] = None
    synopsis: Optional[str] = None
    genre: Optional[str] = None
    theme: Optional[str] = None
    tone: Optional[str] = None
    audience: Optional[str] = None
    conflict: Optional[str] = None
    stakes: Optional[str] = None
    structure: dict[str, Any] = Field(default_factory=dict)
    plot: dict[str, Any] = Field(default_factory=dict)
    character_arcs: dict[str, Any] = Field(default_factory=dict)
    ending: Optional[str] = None
    bible: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class StoryBranchCreate(BaseModel):
    label: str
    branch_name: str = "alt"


class StoryVersionOut(BaseModel):
    id: str
    story_id: str
    label: str
    branch_name: str
    snapshot: dict[str, Any]
    is_active: bool
    created_at: datetime

    model_config = {"from_attributes": True}


class CharacterCreate(BaseModel):
    name: str
    age: Optional[str] = None
    personality: Optional[str] = None
    background: Optional[str] = None
    motivation: Optional[str] = None
    goal: Optional[str] = None
    fear: Optional[str] = None
    strengths: Optional[str] = None
    weaknesses: Optional[str] = None
    arc: Optional[str] = None
    appearance: Optional[str] = None
    clothing: Optional[str] = None
    voice: Optional[str] = None
    metadata: dict[str, Any] = Field(default_factory=dict)


class CharacterReferenceOut(BaseModel):
    id: str
    character_id: str
    asset_id: Optional[str] = None
    label: str = "candidate"
    prompt: Optional[str] = None
    url: Optional[str] = None
    media_kind: str = "IMAGE"
    source: str = "upload"
    is_selected: bool = False
    version: int = 1
    created_at: datetime

    model_config = {"from_attributes": True}


class CharacterOut(BaseModel):
    id: str
    project_id: str
    name: str
    age: Optional[str] = None
    personality: Optional[str] = None
    background: Optional[str] = None
    motivation: Optional[str] = None
    goal: Optional[str] = None
    fear: Optional[str] = None
    strengths: Optional[str] = None
    weaknesses: Optional[str] = None
    arc: Optional[str] = None
    appearance: Optional[str] = None
    clothing: Optional[str] = None
    voice: Optional[str] = None
    references: list[CharacterReferenceOut] = Field(default_factory=list)
    selected_reference_id: Optional[str] = None
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class CharacterUpdate(BaseModel):
    name: Optional[str] = None
    age: Optional[str] = None
    personality: Optional[str] = None
    background: Optional[str] = None
    motivation: Optional[str] = None
    goal: Optional[str] = None
    fear: Optional[str] = None
    strengths: Optional[str] = None
    weaknesses: Optional[str] = None
    arc: Optional[str] = None
    appearance: Optional[str] = None
    clothing: Optional[str] = None
    voice: Optional[str] = None
    metadata: Optional[dict[str, Any]] = None


class CharacterLooksGenerateRequest(BaseModel):
    prompt: Optional[str] = None
    count: int = Field(default=3, ge=1, le=6)
    confirm: bool = False
    media_kind: str = "IMAGE"  # IMAGE | VIDEO (video generate uses mock stills labeled as video concepts)


class LocationOut(BaseModel):
    id: str
    project_id: str
    name: str
    description: Optional[str] = None
    architecture: Optional[str] = None
    environment: Optional[str] = None
    weather: Optional[str] = None
    time_period: Optional[str] = None
    visual_style: Optional[str] = None
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class LocationCreate(BaseModel):
    name: str
    description: Optional[str] = None
    architecture: Optional[str] = None
    environment: Optional[str] = None
    weather: Optional[str] = None
    time_period: Optional[str] = None
    visual_style: Optional[str] = None
    metadata: dict[str, Any] = Field(default_factory=dict)


class WorldEntityCreate(BaseModel):
    kind: str
    name: str
    description: Optional[str] = None
    rules: dict[str, Any] = Field(default_factory=dict)
    metadata: dict[str, Any] = Field(default_factory=dict)


class WorldEntityOut(BaseModel):
    id: str
    project_id: str
    kind: str
    name: str
    description: Optional[str] = None
    rules: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class SceneCreate(BaseModel):
    title: str = "Scene"
    number: int = 1
    act_id: Optional[str] = None
    location_id: Optional[str] = None
    time_of_day: Optional[str] = None
    description: Optional[str] = None
    purpose: Optional[str] = None
    visual_direction: Optional[str] = None
    character_ids: list[str] = Field(default_factory=list)
    sort_order: int = 0


class SceneOut(SceneCreate):
    id: str
    project_id: str
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class ShotCreate(BaseModel):
    title: Optional[str] = None
    scene_id: Optional[str] = None
    number: int = 1
    description: Optional[str] = None
    shot_size: str = "MEDIUM"
    camera_movement: str = "STATIC"
    lens: Optional[str] = None
    duration_sec: float = 6.0
    lighting: Optional[str] = None
    mood: Optional[str] = None
    camera_position: Optional[str] = None
    visual_prompt: Optional[str] = None
    asset_id: Optional[str] = None
    sort_order: int = 0


class ShotFrameOut(BaseModel):
    id: str
    shot_id: str
    asset_id: Optional[str] = None
    label: str = "option"
    prompt: Optional[str] = None
    url: Optional[str] = None
    source: str = "generate"
    is_selected: bool = False
    version: int = 1
    created_at: datetime

    model_config = {"from_attributes": True}


class ShotOut(ShotCreate):
    id: str
    project_id: str
    frames: list[ShotFrameOut] = Field(default_factory=list)
    selected_frame_id: Optional[str] = None
    selected_frame_url: Optional[str] = None
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class ShotFramesGenerateRequest(BaseModel):
    prompt: Optional[str] = None
    count: int = Field(default=3, ge=1, le=6)
    confirm: bool = False


class EpisodeCreate(BaseModel):
    title: str
    number: int = 1
    season_id: Optional[str] = None
    logline: Optional[str] = None
    synopsis: Optional[str] = None


class EpisodeOut(EpisodeCreate):
    id: str
    project_id: str
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class AssetOut(BaseModel):
    id: str
    project_id: str
    type: str
    storage_key: str
    provider: str
    mime_type: Optional[str] = None
    url: Optional[str] = None
    prompt: Optional[str] = None
    width: Optional[int] = None
    height: Optional[int] = None
    duration_sec: Optional[float] = None
    version: int
    created_at: datetime

    model_config = {"from_attributes": True}


class TimelineClipCreate(BaseModel):
    asset_id: Optional[str] = None
    shot_id: Optional[str] = None
    label: Optional[str] = None
    start_sec: float = 0
    end_sec: float = 6
    source_start_sec: float = 0
    source_end_sec: Optional[float] = None
    volume: float = 1.0
    transform: dict[str, Any] = Field(default_factory=dict)
    effects: list[Any] = Field(default_factory=list)
    transition_in: Optional[str] = None
    transition_out: Optional[str] = None
    sort_order: int = 0


class TimelineClipOut(TimelineClipCreate):
    id: str
    track_id: str

    model_config = {"from_attributes": True}


class TimelineTrackOut(BaseModel):
    id: str
    track_type: str
    name: str
    sort_order: int
    muted: bool
    locked: bool
    clips: list[TimelineClipOut] = Field(default_factory=list)

    model_config = {"from_attributes": True}


class TimelineOut(BaseModel):
    id: str
    project_id: str
    name: str
    duration_sec: float
    fps: int
    aspect_ratio: str
    tracks: list[TimelineTrackOut] = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class SuggestionOut(BaseModel):
    id: str
    project_id: str
    suggestion_type: str
    title: str
    body: str
    payload: dict[str, Any] = Field(default_factory=dict)
    status: str
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class SuggestionAction(BaseModel):
    action: str  # ACCEPT | REJECT | MODIFY | APPLY
    payload: dict[str, Any] = Field(default_factory=dict)


class CanonFactIn(BaseModel):
    key: str
    value: str
    category: Optional[str] = None


class CanonPatch(BaseModel):
    story: Optional[StoryUpdate] = None
    style_profile: Optional[dict[str, Any]] = None
    locks: Optional[dict[str, bool]] = None
    facts: Optional[list[CanonFactIn]] = None


class DirectorCinematicRequest(BaseModel):
    scene_id: Optional[str] = None
    text: Optional[str] = None


class ImportTextRequest(BaseModel):
    text: str
    filename: Optional[str] = None


class TimelineTalkRequest(BaseModel):
    instruction: str


class PublicationCreate(BaseModel):
    platform: str
    title: str
    description: str = ""
    hashtags: list[str] = Field(default_factory=list)
    asset_id: Optional[str] = None
    thumbnail_url: Optional[str] = None


class PublicationOut(BaseModel):
    id: str
    project_id: str
    platform: str
    status: str
    external_id: Optional[str] = None
    url: Optional[str] = None
    title: Optional[str] = None
    description: Optional[str] = None
    thumbnail_url: Optional[str] = None
    hashtags: list[str] = Field(default_factory=list)
    error: Optional[str] = None
    published_at: Optional[datetime] = None
    created_at: datetime

    model_config = {"from_attributes": True}


class PublishRequest(BaseModel):
    media_uri: str


class ImageGenerateRequest(BaseModel):
    prompt: str
    confirm: bool = False
    width: int = 1280
    height: int = 720


class VoiceGenerateRequest(BaseModel):
    text: str
    voice: str = "default"
    confirm: bool = False


class MusicGenerateRequest(BaseModel):
    prompt: str
    duration_sec: float = 30
    confirm: bool = False
