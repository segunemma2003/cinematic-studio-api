from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import Optional
from uuid import uuid4

from sqlalchemy import (
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    pass


# --- Legacy enums kept for backward compatibility with existing services ---


class ArtifactType(str, Enum):
    IDEA = "idea"
    OUTLINE = "outline"
    SCREENPLAY = "screenplay"
    SHOT_LIST = "shot_list"
    STORYBOARD_SET = "storyboard_set"
    CLIP = "clip"
    EXPORT_PACK = "export_pack"
    STYLE_BIBLE = "style_bible"
    CHARACTER = "character"
    LOCATION = "location"
    TEXT = "TEXT"
    STORY = "STORY"
    IMAGE = "IMAGE"
    VIDEO = "VIDEO"
    AUDIO = "AUDIO"
    MUSIC = "MUSIC"
    SFX = "SFX"
    SCENE = "SCENE"
    SHOT = "SHOT"
    SCRIPT = "SCRIPT"
    STORYBOARD = "STORYBOARD"
    SUGGESTION = "SUGGESTION"


class JobStatus(str, Enum):
    QUEUED = "queued"
    RUNNING = "running"
    PROCESSING = "processing"
    SUCCEEDED = "succeeded"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


class JobType(str, Enum):
    CHAT = "chat"
    OUTLINE = "outline"
    SCREENPLAY = "screenplay"
    SHOT_LIST = "shot_list"
    STORYBOARD = "storyboard"
    VIDEO = "video"
    IMAGE = "image"
    VOICE = "voice"
    MUSIC = "music"
    SFX = "sfx"
    EXPORT = "export"
    RENDER = "render"
    RAG_INGEST = "rag_ingest"
    SOCIAL_CLIP = "social_clip"
    PUBLISH = "publish"


class ChunkAssetType(str, Enum):
    CHARACTER = "character"
    LOCATION = "location"
    STYLE = "style"
    SCENE = "scene"
    NOTE = "note"
    SCRIPT = "script"
    REFERENCE = "reference"
    STORY = "story"
    WORLD = "world"
    FACT = "fact"


class User(Base):
    __tablename__ = "users"

    id: Mapped[str] = mapped_column(UUID(as_uuid=False), primary_key=True, default=lambda: str(uuid4()))
    cognito_sub: Mapped[Optional[str]] = mapped_column(String(128), unique=True, nullable=True)
    email: Mapped[str] = mapped_column(String(320), unique=True, index=True)
    display_name: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    credits: Mapped[int] = mapped_column(Integer, default=1000)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    projects: Mapped[list["Project"]] = relationship(back_populates="owner")


class Project(Base):
    __tablename__ = "projects"

    id: Mapped[str] = mapped_column(UUID(as_uuid=False), primary_key=True, default=lambda: str(uuid4()))
    owner_id: Mapped[str] = mapped_column(UUID(as_uuid=False), ForeignKey("users.id", ondelete="CASCADE"))
    title: Mapped[str] = mapped_column(String(255))
    genre: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    logline: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    platform_targets: Mapped[list] = mapped_column(JSONB, default=list)
    style_profile: Mapped[dict] = mapped_column(JSONB, default=dict)
    status: Mapped[str] = mapped_column(String(40), default="draft")
    project_type: Mapped[str] = mapped_column(String(20), default="ONE_OFF")
    format: Mapped[str] = mapped_column(String(40), default="SHORT_FILM")
    premise: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    synopsis: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    theme: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    tone: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    audience: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    conflict: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    stakes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    owner: Mapped["User"] = relationship(back_populates="projects")
    artifacts: Mapped[list["Artifact"]] = relationship(back_populates="project", cascade="all, delete-orphan")
    jobs: Mapped[list["GenerationJob"]] = relationship(back_populates="project", cascade="all, delete-orphan")
    chunks: Mapped[list["ProjectChunk"]] = relationship(back_populates="project", cascade="all, delete-orphan")
    messages: Mapped[list["ChatMessage"]] = relationship(back_populates="project", cascade="all, delete-orphan")
    stories: Mapped[list["Story"]] = relationship(back_populates="project", cascade="all, delete-orphan")
    characters: Mapped[list["Character"]] = relationship(back_populates="project", cascade="all, delete-orphan")
    locations: Mapped[list["Location"]] = relationship(back_populates="project", cascade="all, delete-orphan")
    world_entities: Mapped[list["WorldEntity"]] = relationship(back_populates="project", cascade="all, delete-orphan")
    seasons: Mapped[list["Season"]] = relationship(back_populates="project", cascade="all, delete-orphan")
    acts: Mapped[list["Act"]] = relationship(back_populates="project", cascade="all, delete-orphan")
    assets: Mapped[list["Asset"]] = relationship(back_populates="project", cascade="all, delete-orphan")
    conversations: Mapped[list["Conversation"]] = relationship(back_populates="project", cascade="all, delete-orphan")
    timelines: Mapped[list["Timeline"]] = relationship(back_populates="project", cascade="all, delete-orphan")
    timeline_events: Mapped[list["TimelineEvent"]] = relationship(
        back_populates="project", cascade="all, delete-orphan"
    )
    suggestions: Mapped[list["CreativeSuggestion"]] = relationship(
        back_populates="project", cascade="all, delete-orphan"
    )
    exports: Mapped[list["Export"]] = relationship(back_populates="project", cascade="all, delete-orphan")
    publications: Mapped[list["Publication"]] = relationship(back_populates="project", cascade="all, delete-orphan")
    usage_events: Mapped[list["AIUsage"]] = relationship(back_populates="project", cascade="all, delete-orphan")
    domain_events: Mapped[list["DomainEvent"]] = relationship(back_populates="project", cascade="all, delete-orphan")


class Story(Base):
    __tablename__ = "stories"

    id: Mapped[str] = mapped_column(UUID(as_uuid=False), primary_key=True, default=lambda: str(uuid4()))
    project_id: Mapped[str] = mapped_column(UUID(as_uuid=False), ForeignKey("projects.id", ondelete="CASCADE"))
    title: Mapped[str] = mapped_column(String(255), default="Main Story")
    is_main: Mapped[bool] = mapped_column(Boolean, default=True)
    idea: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    premise: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    logline: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    synopsis: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    genre: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    theme: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    tone: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    audience: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    conflict: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    stakes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    structure: Mapped[dict] = mapped_column(JSONB, default=dict)
    plot: Mapped[dict] = mapped_column(JSONB, default=dict)
    character_arcs: Mapped[dict] = mapped_column(JSONB, default=dict)
    ending: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    bible: Mapped[dict] = mapped_column(JSONB, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    project: Mapped["Project"] = relationship(back_populates="stories")
    versions: Mapped[list["StoryVersion"]] = relationship(back_populates="story", cascade="all, delete-orphan")
    facts: Mapped[list["StoryFact"]] = relationship(back_populates="story", cascade="all, delete-orphan")


class StoryVersion(Base):
    __tablename__ = "story_versions"

    id: Mapped[str] = mapped_column(UUID(as_uuid=False), primary_key=True, default=lambda: str(uuid4()))
    story_id: Mapped[str] = mapped_column(UUID(as_uuid=False), ForeignKey("stories.id", ondelete="CASCADE"))
    label: Mapped[str] = mapped_column(String(120))
    branch_name: Mapped[str] = mapped_column(String(120), default="main")
    snapshot: Mapped[dict] = mapped_column(JSONB, default=dict)
    parent_version_id: Mapped[Optional[str]] = mapped_column(UUID(as_uuid=False), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    story: Mapped["Story"] = relationship(back_populates="versions")


class StoryFact(Base):
    __tablename__ = "story_facts"

    id: Mapped[str] = mapped_column(UUID(as_uuid=False), primary_key=True, default=lambda: str(uuid4()))
    story_id: Mapped[str] = mapped_column(UUID(as_uuid=False), ForeignKey("stories.id", ondelete="CASCADE"))
    project_id: Mapped[str] = mapped_column(UUID(as_uuid=False), ForeignKey("projects.id", ondelete="CASCADE"))
    key: Mapped[str] = mapped_column(String(255))
    value: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(40), default="CANON")
    category: Mapped[Optional[str]] = mapped_column(String(80), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    story: Mapped["Story"] = relationship(back_populates="facts")


class Character(Base):
    __tablename__ = "characters"

    id: Mapped[str] = mapped_column(UUID(as_uuid=False), primary_key=True, default=lambda: str(uuid4()))
    project_id: Mapped[str] = mapped_column(UUID(as_uuid=False), ForeignKey("projects.id", ondelete="CASCADE"))
    name: Mapped[str] = mapped_column(String(255))
    age: Mapped[Optional[str]] = mapped_column(String(40), nullable=True)
    personality: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    background: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    motivation: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    goal: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    fear: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    strengths: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    weaknesses: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    arc: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    appearance: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    clothing: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    voice: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    metadata_json: Mapped[dict] = mapped_column("metadata", JSONB, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    project: Mapped["Project"] = relationship(back_populates="characters")
    references: Mapped[list["CharacterReference"]] = relationship(
        back_populates="character", cascade="all, delete-orphan"
    )
    relationships_from: Mapped[list["CharacterRelationship"]] = relationship(
        back_populates="from_character",
        foreign_keys="CharacterRelationship.from_character_id",
        cascade="all, delete-orphan",
    )


class CharacterReference(Base):
    __tablename__ = "character_references"

    id: Mapped[str] = mapped_column(UUID(as_uuid=False), primary_key=True, default=lambda: str(uuid4()))
    character_id: Mapped[str] = mapped_column(UUID(as_uuid=False), ForeignKey("characters.id", ondelete="CASCADE"))
    asset_id: Mapped[Optional[str]] = mapped_column(UUID(as_uuid=False), ForeignKey("assets.id"), nullable=True)
    label: Mapped[str] = mapped_column(String(120), default="candidate")
    prompt: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    url: Mapped[Optional[str]] = mapped_column(String(1024), nullable=True)
    media_kind: Mapped[str] = mapped_column(String(40), default="IMAGE")  # IMAGE | VIDEO
    source: Mapped[str] = mapped_column(String(40), default="upload")  # upload | generate
    is_selected: Mapped[bool] = mapped_column(Boolean, default=False)
    version: Mapped[int] = mapped_column(Integer, default=1)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    character: Mapped["Character"] = relationship(back_populates="references")


class CharacterRelationship(Base):
    __tablename__ = "character_relationships"

    id: Mapped[str] = mapped_column(UUID(as_uuid=False), primary_key=True, default=lambda: str(uuid4()))
    project_id: Mapped[str] = mapped_column(UUID(as_uuid=False), ForeignKey("projects.id", ondelete="CASCADE"))
    from_character_id: Mapped[str] = mapped_column(UUID(as_uuid=False), ForeignKey("characters.id", ondelete="CASCADE"))
    to_character_id: Mapped[str] = mapped_column(UUID(as_uuid=False), ForeignKey("characters.id", ondelete="CASCADE"))
    relationship_type: Mapped[str] = mapped_column(String(40))
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    from_character: Mapped["Character"] = relationship(
        back_populates="relationships_from", foreign_keys=[from_character_id]
    )


class Location(Base):
    __tablename__ = "locations"

    id: Mapped[str] = mapped_column(UUID(as_uuid=False), primary_key=True, default=lambda: str(uuid4()))
    project_id: Mapped[str] = mapped_column(UUID(as_uuid=False), ForeignKey("projects.id", ondelete="CASCADE"))
    name: Mapped[str] = mapped_column(String(255))
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    architecture: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    environment: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    weather: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    time_period: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    visual_style: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    metadata_json: Mapped[dict] = mapped_column("metadata", JSONB, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    project: Mapped["Project"] = relationship(back_populates="locations")
    references: Mapped[list["LocationReference"]] = relationship(
        back_populates="location", cascade="all, delete-orphan"
    )


class LocationReference(Base):
    __tablename__ = "location_references"

    id: Mapped[str] = mapped_column(UUID(as_uuid=False), primary_key=True, default=lambda: str(uuid4()))
    location_id: Mapped[str] = mapped_column(UUID(as_uuid=False), ForeignKey("locations.id", ondelete="CASCADE"))
    asset_id: Mapped[Optional[str]] = mapped_column(UUID(as_uuid=False), ForeignKey("assets.id"), nullable=True)
    label: Mapped[str] = mapped_column(String(120), default="primary")
    prompt: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    url: Mapped[Optional[str]] = mapped_column(String(1024), nullable=True)
    version: Mapped[int] = mapped_column(Integer, default=1)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    location: Mapped["Location"] = relationship(back_populates="references")


class WorldEntity(Base):
    __tablename__ = "world_entities"

    id: Mapped[str] = mapped_column(UUID(as_uuid=False), primary_key=True, default=lambda: str(uuid4()))
    project_id: Mapped[str] = mapped_column(UUID(as_uuid=False), ForeignKey("projects.id", ondelete="CASCADE"))
    kind: Mapped[str] = mapped_column(String(40))
    name: Mapped[str] = mapped_column(String(255))
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    rules: Mapped[dict] = mapped_column(JSONB, default=dict)
    metadata_json: Mapped[dict] = mapped_column("metadata", JSONB, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    project: Mapped["Project"] = relationship(back_populates="world_entities")


class Season(Base):
    __tablename__ = "seasons"

    id: Mapped[str] = mapped_column(UUID(as_uuid=False), primary_key=True, default=lambda: str(uuid4()))
    project_id: Mapped[str] = mapped_column(UUID(as_uuid=False), ForeignKey("projects.id", ondelete="CASCADE"))
    number: Mapped[int] = mapped_column(Integer, default=1)
    title: Mapped[str] = mapped_column(String(255), default="Season 1")
    synopsis: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    project: Mapped["Project"] = relationship(back_populates="seasons")
    episodes: Mapped[list["Episode"]] = relationship(back_populates="season", cascade="all, delete-orphan")


class Episode(Base):
    __tablename__ = "episodes"

    id: Mapped[str] = mapped_column(UUID(as_uuid=False), primary_key=True, default=lambda: str(uuid4()))
    project_id: Mapped[str] = mapped_column(UUID(as_uuid=False), ForeignKey("projects.id", ondelete="CASCADE"))
    season_id: Mapped[Optional[str]] = mapped_column(
        UUID(as_uuid=False), ForeignKey("seasons.id", ondelete="SET NULL"), nullable=True
    )
    number: Mapped[int] = mapped_column(Integer, default=1)
    title: Mapped[str] = mapped_column(String(255))
    logline: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    synopsis: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    season: Mapped[Optional["Season"]] = relationship(back_populates="episodes")
    acts: Mapped[list["Act"]] = relationship(back_populates="episode", cascade="all, delete-orphan")


class Act(Base):
    __tablename__ = "acts"

    id: Mapped[str] = mapped_column(UUID(as_uuid=False), primary_key=True, default=lambda: str(uuid4()))
    project_id: Mapped[str] = mapped_column(UUID(as_uuid=False), ForeignKey("projects.id", ondelete="CASCADE"))
    episode_id: Mapped[Optional[str]] = mapped_column(
        UUID(as_uuid=False), ForeignKey("episodes.id", ondelete="CASCADE"), nullable=True
    )
    number: Mapped[int] = mapped_column(Integer, default=1)
    title: Mapped[str] = mapped_column(String(255), default="Act 1")
    summary: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    project: Mapped["Project"] = relationship(back_populates="acts")
    episode: Mapped[Optional["Episode"]] = relationship(back_populates="acts")
    scenes: Mapped[list["Scene"]] = relationship(back_populates="act", cascade="all, delete-orphan")


class Scene(Base):
    __tablename__ = "scenes"

    id: Mapped[str] = mapped_column(UUID(as_uuid=False), primary_key=True, default=lambda: str(uuid4()))
    project_id: Mapped[str] = mapped_column(UUID(as_uuid=False), ForeignKey("projects.id", ondelete="CASCADE"))
    act_id: Mapped[Optional[str]] = mapped_column(
        UUID(as_uuid=False), ForeignKey("acts.id", ondelete="CASCADE"), nullable=True
    )
    location_id: Mapped[Optional[str]] = mapped_column(
        UUID(as_uuid=False), ForeignKey("locations.id", ondelete="SET NULL"), nullable=True
    )
    number: Mapped[int] = mapped_column(Integer, default=1)
    title: Mapped[str] = mapped_column(String(255), default="Scene")
    time_of_day: Mapped[Optional[str]] = mapped_column(String(40), nullable=True)
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    purpose: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    visual_direction: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    character_ids: Mapped[list] = mapped_column(JSONB, default=list)
    sort_order: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    act: Mapped[Optional["Act"]] = relationship(back_populates="scenes")
    dialogues: Mapped[list["Dialogue"]] = relationship(back_populates="scene", cascade="all, delete-orphan")
    shots: Mapped[list["Shot"]] = relationship(back_populates="scene", cascade="all, delete-orphan")


class Dialogue(Base):
    __tablename__ = "dialogues"

    id: Mapped[str] = mapped_column(UUID(as_uuid=False), primary_key=True, default=lambda: str(uuid4()))
    scene_id: Mapped[str] = mapped_column(UUID(as_uuid=False), ForeignKey("scenes.id", ondelete="CASCADE"))
    character_id: Mapped[Optional[str]] = mapped_column(
        UUID(as_uuid=False), ForeignKey("characters.id", ondelete="SET NULL"), nullable=True
    )
    character_name: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    text: Mapped[str] = mapped_column(Text)
    emotion: Mapped[Optional[str]] = mapped_column(String(80), nullable=True)
    delivery: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    sort_order: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    scene: Mapped["Scene"] = relationship(back_populates="dialogues")


class Shot(Base):
    __tablename__ = "shots"

    id: Mapped[str] = mapped_column(UUID(as_uuid=False), primary_key=True, default=lambda: str(uuid4()))
    project_id: Mapped[str] = mapped_column(UUID(as_uuid=False), ForeignKey("projects.id", ondelete="CASCADE"))
    scene_id: Mapped[Optional[str]] = mapped_column(
        UUID(as_uuid=False), ForeignKey("scenes.id", ondelete="CASCADE"), nullable=True
    )
    number: Mapped[int] = mapped_column(Integer, default=1)
    title: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    shot_size: Mapped[str] = mapped_column(String(40), default="MEDIUM")
    camera_movement: Mapped[str] = mapped_column(String(40), default="STATIC")
    lens: Mapped[Optional[str]] = mapped_column(String(80), nullable=True)
    duration_sec: Mapped[float] = mapped_column(Float, default=6.0)
    lighting: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    mood: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    camera_position: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    visual_prompt: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    asset_id: Mapped[Optional[str]] = mapped_column(UUID(as_uuid=False), ForeignKey("assets.id"), nullable=True)
    sort_order: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    scene: Mapped[Optional["Scene"]] = relationship(back_populates="shots")
    frames: Mapped[list["ShotFrame"]] = relationship(back_populates="shot", cascade="all, delete-orphan")


class ShotFrame(Base):
    """Candidate stills for a shot — generate 3, pick one as canon."""

    __tablename__ = "shot_frames"

    id: Mapped[str] = mapped_column(UUID(as_uuid=False), primary_key=True, default=lambda: str(uuid4()))
    shot_id: Mapped[str] = mapped_column(UUID(as_uuid=False), ForeignKey("shots.id", ondelete="CASCADE"))
    asset_id: Mapped[Optional[str]] = mapped_column(UUID(as_uuid=False), ForeignKey("assets.id"), nullable=True)
    label: Mapped[str] = mapped_column(String(120), default="option")
    prompt: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    url: Mapped[Optional[str]] = mapped_column(String(2048), nullable=True)
    source: Mapped[str] = mapped_column(String(40), default="generate")
    is_selected: Mapped[bool] = mapped_column(Boolean, default=False)
    version: Mapped[int] = mapped_column(Integer, default=1)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    shot: Mapped["Shot"] = relationship(back_populates="frames")


class Asset(Base):
    __tablename__ = "assets"

    id: Mapped[str] = mapped_column(UUID(as_uuid=False), primary_key=True, default=lambda: str(uuid4()))
    project_id: Mapped[str] = mapped_column(UUID(as_uuid=False), ForeignKey("projects.id", ondelete="CASCADE"))
    type: Mapped[str] = mapped_column(String(40))
    storage_key: Mapped[str] = mapped_column(String(1024))
    provider: Mapped[str] = mapped_column(String(80), default="local")
    provider_id: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    mime_type: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    size_bytes: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    width: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    height: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    duration_sec: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    prompt: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    url: Mapped[Optional[str]] = mapped_column(String(2048), nullable=True)
    metadata_json: Mapped[dict] = mapped_column("metadata", JSONB, default=dict)
    parent_asset_id: Mapped[Optional[str]] = mapped_column(UUID(as_uuid=False), nullable=True)
    version: Mapped[int] = mapped_column(Integer, default=1)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    project: Mapped["Project"] = relationship(back_populates="assets")
    versions: Mapped[list["AssetVersion"]] = relationship(back_populates="asset", cascade="all, delete-orphan")


class AssetVersion(Base):
    __tablename__ = "asset_versions"

    id: Mapped[str] = mapped_column(UUID(as_uuid=False), primary_key=True, default=lambda: str(uuid4()))
    asset_id: Mapped[str] = mapped_column(UUID(as_uuid=False), ForeignKey("assets.id", ondelete="CASCADE"))
    version: Mapped[int] = mapped_column(Integer)
    storage_key: Mapped[str] = mapped_column(String(1024))
    url: Mapped[Optional[str]] = mapped_column(String(2048), nullable=True)
    prompt: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    metadata_json: Mapped[dict] = mapped_column("metadata", JSONB, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    asset: Mapped["Asset"] = relationship(back_populates="versions")


class Artifact(Base):
    __tablename__ = "artifacts"
    __table_args__ = (UniqueConstraint("project_id", "type", "version", name="uq_artifact_version"),)

    id: Mapped[str] = mapped_column(UUID(as_uuid=False), primary_key=True, default=lambda: str(uuid4()))
    project_id: Mapped[str] = mapped_column(UUID(as_uuid=False), ForeignKey("projects.id", ondelete="CASCADE"))
    type: Mapped[str] = mapped_column(String(40))
    version: Mapped[int] = mapped_column(Integer, default=1)
    title: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    content: Mapped[dict] = mapped_column(JSONB, default=dict)
    s3_uri: Mapped[Optional[str]] = mapped_column(String(1024), nullable=True)
    approved: Mapped[bool] = mapped_column(Boolean, default=False)
    status: Mapped[str] = mapped_column(String(40), default="PROPOSED")
    conversation_id: Mapped[Optional[str]] = mapped_column(UUID(as_uuid=False), nullable=True)
    message_id: Mapped[Optional[str]] = mapped_column(UUID(as_uuid=False), nullable=True)
    asset_id: Mapped[Optional[str]] = mapped_column(UUID(as_uuid=False), ForeignKey("assets.id"), nullable=True)
    parent_artifact_id: Mapped[Optional[str]] = mapped_column(UUID(as_uuid=False), nullable=True)
    metadata_json: Mapped[dict] = mapped_column("metadata", JSONB, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    project: Mapped["Project"] = relationship(back_populates="artifacts")


class Conversation(Base):
    __tablename__ = "conversations"

    id: Mapped[str] = mapped_column(UUID(as_uuid=False), primary_key=True, default=lambda: str(uuid4()))
    project_id: Mapped[str] = mapped_column(UUID(as_uuid=False), ForeignKey("projects.id", ondelete="CASCADE"))
    title: Mapped[str] = mapped_column(String(255), default="Creative Chat")
    is_primary: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    project: Mapped["Project"] = relationship(back_populates="conversations")
    branches: Mapped[list["ConversationBranch"]] = relationship(
        back_populates="conversation", cascade="all, delete-orphan"
    )
    messages: Mapped[list["Message"]] = relationship(back_populates="conversation", cascade="all, delete-orphan")


class ConversationBranch(Base):
    __tablename__ = "conversation_branches"

    id: Mapped[str] = mapped_column(UUID(as_uuid=False), primary_key=True, default=lambda: str(uuid4()))
    conversation_id: Mapped[str] = mapped_column(
        UUID(as_uuid=False), ForeignKey("conversations.id", ondelete="CASCADE")
    )
    name: Mapped[str] = mapped_column(String(120), default="main")
    parent_branch_id: Mapped[Optional[str]] = mapped_column(UUID(as_uuid=False), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    conversation: Mapped["Conversation"] = relationship(back_populates="branches")


class Message(Base):
    """Rich chat message (new system). ChatMessage kept for legacy endpoints."""

    __tablename__ = "messages"

    id: Mapped[str] = mapped_column(UUID(as_uuid=False), primary_key=True, default=lambda: str(uuid4()))
    conversation_id: Mapped[str] = mapped_column(
        UUID(as_uuid=False), ForeignKey("conversations.id", ondelete="CASCADE")
    )
    project_id: Mapped[str] = mapped_column(UUID(as_uuid=False), ForeignKey("projects.id", ondelete="CASCADE"))
    branch_id: Mapped[Optional[str]] = mapped_column(UUID(as_uuid=False), nullable=True)
    role: Mapped[str] = mapped_column(String(20))
    content: Mapped[str] = mapped_column(Text)
    blocks: Mapped[list] = mapped_column(JSONB, default=list)
    citations: Mapped[list] = mapped_column(JSONB, default=list)
    tool_calls: Mapped[list] = mapped_column(JSONB, default=list)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    conversation: Mapped["Conversation"] = relationship(back_populates="messages")


class ChatMessage(Base):
    """Legacy flat chat messages (still used by /chat)."""

    __tablename__ = "chat_messages"

    id: Mapped[str] = mapped_column(UUID(as_uuid=False), primary_key=True, default=lambda: str(uuid4()))
    project_id: Mapped[str] = mapped_column(UUID(as_uuid=False), ForeignKey("projects.id", ondelete="CASCADE"))
    role: Mapped[str] = mapped_column(String(20))
    content: Mapped[str] = mapped_column(Text)
    citations: Mapped[list] = mapped_column(JSONB, default=list)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    project: Mapped["Project"] = relationship(back_populates="messages")


class CreativeSuggestion(Base):
    __tablename__ = "creative_suggestions"

    id: Mapped[str] = mapped_column(UUID(as_uuid=False), primary_key=True, default=lambda: str(uuid4()))
    project_id: Mapped[str] = mapped_column(UUID(as_uuid=False), ForeignKey("projects.id", ondelete="CASCADE"))
    suggestion_type: Mapped[str] = mapped_column(String(80))
    title: Mapped[str] = mapped_column(String(255))
    body: Mapped[str] = mapped_column(Text)
    payload: Mapped[dict] = mapped_column(JSONB, default=dict)
    status: Mapped[str] = mapped_column(String(40), default="PENDING")
    message_id: Mapped[Optional[str]] = mapped_column(UUID(as_uuid=False), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    project: Mapped["Project"] = relationship(back_populates="suggestions")


class GenerationJob(Base):
    __tablename__ = "generation_jobs"

    id: Mapped[str] = mapped_column(UUID(as_uuid=False), primary_key=True, default=lambda: str(uuid4()))
    project_id: Mapped[str] = mapped_column(UUID(as_uuid=False), ForeignKey("projects.id", ondelete="CASCADE"))
    user_id: Mapped[Optional[str]] = mapped_column(UUID(as_uuid=False), ForeignKey("users.id"), nullable=True)
    job_type: Mapped[str] = mapped_column(String(40))
    provider: Mapped[str] = mapped_column(String(80), default="mock")
    provider_job_id: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    status: Mapped[str] = mapped_column(String(40), default=JobStatus.QUEUED.value)
    progress: Mapped[int] = mapped_column(Integer, default=0)
    prompt: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    input_payload: Mapped[dict] = mapped_column(JSONB, default=dict)
    result_payload: Mapped[dict] = mapped_column(JSONB, default=dict)
    result_asset_id: Mapped[Optional[str]] = mapped_column(UUID(as_uuid=False), ForeignKey("assets.id"), nullable=True)
    error_message: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    external_job_id: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    cost_credits: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    started_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    project: Mapped["Project"] = relationship(back_populates="jobs")


class ProjectChunk(Base):
    __tablename__ = "project_chunks"

    id: Mapped[str] = mapped_column(UUID(as_uuid=False), primary_key=True, default=lambda: str(uuid4()))
    project_id: Mapped[str] = mapped_column(
        UUID(as_uuid=False), ForeignKey("projects.id", ondelete="CASCADE"), index=True
    )
    asset_type: Mapped[str] = mapped_column(String(40), index=True)
    source_artifact_id: Mapped[Optional[str]] = mapped_column(UUID(as_uuid=False), nullable=True)
    content: Mapped[str] = mapped_column(Text)
    memory_status: Mapped[str] = mapped_column(String(40), default="CANON")
    metadata_json: Mapped[dict] = mapped_column("metadata", JSONB, default=dict)
    # Stored as JSON array so local Postgres works without pgvector; RAG falls back to token overlap
    embedding: Mapped[Optional[list]] = mapped_column(JSONB, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    project: Mapped["Project"] = relationship(back_populates="chunks")


class TimelineEvent(Base):
    """Story continuity timeline (ages, births, wars, etc.)."""

    __tablename__ = "timeline_events"

    id: Mapped[str] = mapped_column(UUID(as_uuid=False), primary_key=True, default=lambda: str(uuid4()))
    project_id: Mapped[str] = mapped_column(UUID(as_uuid=False), ForeignKey("projects.id", ondelete="CASCADE"))
    title: Mapped[str] = mapped_column(String(255))
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    event_type: Mapped[str] = mapped_column(String(80), default="event")
    occurred_at_label: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    sort_order: Mapped[int] = mapped_column(Integer, default=0)
    related_ids: Mapped[dict] = mapped_column(JSONB, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    project: Mapped["Project"] = relationship(back_populates="timeline_events")


class Timeline(Base):
    """Production assembly timeline (NLE)."""

    __tablename__ = "timelines"

    id: Mapped[str] = mapped_column(UUID(as_uuid=False), primary_key=True, default=lambda: str(uuid4()))
    project_id: Mapped[str] = mapped_column(UUID(as_uuid=False), ForeignKey("projects.id", ondelete="CASCADE"))
    name: Mapped[str] = mapped_column(String(255), default="Main Timeline")
    duration_sec: Mapped[float] = mapped_column(Float, default=0)
    fps: Mapped[int] = mapped_column(Integer, default=24)
    aspect_ratio: Mapped[str] = mapped_column(String(20), default="16:9")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    project: Mapped["Project"] = relationship(back_populates="timelines")
    tracks: Mapped[list["TimelineTrack"]] = relationship(back_populates="timeline", cascade="all, delete-orphan")


class TimelineTrack(Base):
    __tablename__ = "timeline_tracks"

    id: Mapped[str] = mapped_column(UUID(as_uuid=False), primary_key=True, default=lambda: str(uuid4()))
    timeline_id: Mapped[str] = mapped_column(UUID(as_uuid=False), ForeignKey("timelines.id", ondelete="CASCADE"))
    track_type: Mapped[str] = mapped_column(String(40))
    name: Mapped[str] = mapped_column(String(120))
    sort_order: Mapped[int] = mapped_column(Integer, default=0)
    muted: Mapped[bool] = mapped_column(Boolean, default=False)
    locked: Mapped[bool] = mapped_column(Boolean, default=False)

    timeline: Mapped["Timeline"] = relationship(back_populates="tracks")
    clips: Mapped[list["TimelineClip"]] = relationship(back_populates="track", cascade="all, delete-orphan")


class TimelineClip(Base):
    __tablename__ = "timeline_clips"

    id: Mapped[str] = mapped_column(UUID(as_uuid=False), primary_key=True, default=lambda: str(uuid4()))
    track_id: Mapped[str] = mapped_column(UUID(as_uuid=False), ForeignKey("timeline_tracks.id", ondelete="CASCADE"))
    asset_id: Mapped[Optional[str]] = mapped_column(UUID(as_uuid=False), ForeignKey("assets.id"), nullable=True)
    shot_id: Mapped[Optional[str]] = mapped_column(UUID(as_uuid=False), ForeignKey("shots.id"), nullable=True)
    label: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    start_sec: Mapped[float] = mapped_column(Float, default=0)
    end_sec: Mapped[float] = mapped_column(Float, default=6)
    source_start_sec: Mapped[float] = mapped_column(Float, default=0)
    source_end_sec: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    volume: Mapped[float] = mapped_column(Float, default=1.0)
    transform: Mapped[dict] = mapped_column(JSONB, default=dict)
    effects: Mapped[list] = mapped_column(JSONB, default=list)
    transition_in: Mapped[Optional[str]] = mapped_column(String(80), nullable=True)
    transition_out: Mapped[Optional[str]] = mapped_column(String(80), nullable=True)
    sort_order: Mapped[int] = mapped_column(Integer, default=0)

    track: Mapped["TimelineTrack"] = relationship(back_populates="clips")


class Export(Base):
    __tablename__ = "exports"

    id: Mapped[str] = mapped_column(UUID(as_uuid=False), primary_key=True, default=lambda: str(uuid4()))
    project_id: Mapped[str] = mapped_column(UUID(as_uuid=False), ForeignKey("projects.id", ondelete="CASCADE"))
    timeline_id: Mapped[Optional[str]] = mapped_column(UUID(as_uuid=False), ForeignKey("timelines.id"), nullable=True)
    job_id: Mapped[Optional[str]] = mapped_column(UUID(as_uuid=False), ForeignKey("generation_jobs.id"), nullable=True)
    aspect_ratios: Mapped[list] = mapped_column(JSONB, default=list)
    status: Mapped[str] = mapped_column(String(40), default="queued")
    result_uris: Mapped[dict] = mapped_column(JSONB, default=dict)
    metadata_json: Mapped[dict] = mapped_column("metadata", JSONB, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    completed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    project: Mapped["Project"] = relationship(back_populates="exports")


class Publication(Base):
    __tablename__ = "publications"

    id: Mapped[str] = mapped_column(UUID(as_uuid=False), primary_key=True, default=lambda: str(uuid4()))
    project_id: Mapped[str] = mapped_column(UUID(as_uuid=False), ForeignKey("projects.id", ondelete="CASCADE"))
    platform: Mapped[str] = mapped_column(String(40))
    status: Mapped[str] = mapped_column(String(40), default="DRAFT")
    external_id: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    url: Mapped[Optional[str]] = mapped_column(String(2048), nullable=True)
    title: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    thumbnail_url: Mapped[Optional[str]] = mapped_column(String(2048), nullable=True)
    hashtags: Mapped[list] = mapped_column(JSONB, default=list)
    asset_id: Mapped[Optional[str]] = mapped_column(UUID(as_uuid=False), ForeignKey("assets.id"), nullable=True)
    error: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    published_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    project: Mapped["Project"] = relationship(back_populates="publications")


class AIProvider(Base):
    __tablename__ = "ai_providers"

    id: Mapped[str] = mapped_column(UUID(as_uuid=False), primary_key=True, default=lambda: str(uuid4()))
    name: Mapped[str] = mapped_column(String(80), unique=True)
    kind: Mapped[str] = mapped_column(String(40))
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    config: Mapped[dict] = mapped_column(JSONB, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class AIUsage(Base):
    __tablename__ = "ai_usage"

    id: Mapped[str] = mapped_column(UUID(as_uuid=False), primary_key=True, default=lambda: str(uuid4()))
    project_id: Mapped[Optional[str]] = mapped_column(
        UUID(as_uuid=False), ForeignKey("projects.id", ondelete="SET NULL"), nullable=True
    )
    user_id: Mapped[Optional[str]] = mapped_column(UUID(as_uuid=False), ForeignKey("users.id"), nullable=True)
    provider: Mapped[str] = mapped_column(String(80))
    model: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    operation: Mapped[str] = mapped_column(String(80))
    tokens_in: Mapped[int] = mapped_column(Integer, default=0)
    tokens_out: Mapped[int] = mapped_column(Integer, default=0)
    cost_credits: Mapped[int] = mapped_column(Integer, default=0)
    latency_ms: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    metadata_json: Mapped[dict] = mapped_column("metadata", JSONB, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    project: Mapped[Optional["Project"]] = relationship(back_populates="usage_events")


class DomainEvent(Base):
    __tablename__ = "domain_events"

    id: Mapped[str] = mapped_column(UUID(as_uuid=False), primary_key=True, default=lambda: str(uuid4()))
    project_id: Mapped[Optional[str]] = mapped_column(
        UUID(as_uuid=False), ForeignKey("projects.id", ondelete="CASCADE"), nullable=True
    )
    event_type: Mapped[str] = mapped_column(String(80), index=True)
    payload: Mapped[dict] = mapped_column(JSONB, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    project: Mapped[Optional["Project"]] = relationship(back_populates="domain_events")
