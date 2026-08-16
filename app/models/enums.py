"""Shared domain enums for the Story & Cinematic Studio."""

from __future__ import annotations

from enum import Enum


class ProjectType(str, Enum):
    ONE_OFF = "ONE_OFF"
    SERIES = "SERIES"


class ProjectFormat(str, Enum):
    MOVIE = "MOVIE"
    SHORT_FILM = "SHORT_FILM"
    NARRATED_STORY = "NARRATED_STORY"
    CARTOON = "CARTOON"
    ANIMATION = "ANIMATION"
    DOCUMENTARY = "DOCUMENTARY"
    SOCIAL_VIDEO = "SOCIAL_VIDEO"
    OTHER = "OTHER"


class MemoryStatus(str, Enum):
    TEMPORARY = "TEMPORARY"
    SUGGESTION = "SUGGESTION"
    PROPOSED = "PROPOSED"
    CANON = "CANON"
    ARCHIVED = "ARCHIVED"


class SuggestionStatus(str, Enum):
    PENDING = "PENDING"
    ACCEPTED = "ACCEPTED"
    REJECTED = "REJECTED"
    MODIFIED = "MODIFIED"
    APPLIED = "APPLIED"


class RelationshipType(str, Enum):
    FATHER_OF = "FATHER_OF"
    MOTHER_OF = "MOTHER_OF"
    BROTHER_OF = "BROTHER_OF"
    SISTER_OF = "SISTER_OF"
    FRIEND_OF = "FRIEND_OF"
    ENEMY_OF = "ENEMY_OF"
    LOVES = "LOVES"
    MARRIED_TO = "MARRIED_TO"
    BETRAYED_BY = "BETRAYED_BY"
    ALLY_OF = "ALLY_OF"
    MENTOR_OF = "MENTOR_OF"
    RIVAL_OF = "RIVAL_OF"
    OTHER = "OTHER"


class ShotSize(str, Enum):
    WIDE = "WIDE"
    MEDIUM = "MEDIUM"
    CLOSE_UP = "CLOSE_UP"
    EXTREME_CLOSE_UP = "EXTREME_CLOSE_UP"
    POV = "POV"
    OVER_SHOULDER = "OVER_SHOULDER"


class CameraMovement(str, Enum):
    STATIC = "STATIC"
    PAN = "PAN"
    TILT = "TILT"
    DOLLY = "DOLLY"
    TRACKING = "TRACKING"
    CRANE = "CRANE"
    HANDHELD = "HANDHELD"
    ZOOM = "ZOOM"


class AssetType(str, Enum):
    IMAGE = "IMAGE"
    VIDEO = "VIDEO"
    AUDIO = "AUDIO"
    MUSIC = "MUSIC"
    SFX = "SFX"
    VOICE = "VOICE"
    DOCUMENT = "DOCUMENT"
    REFERENCE = "REFERENCE"


class ArtifactKind(str, Enum):
    TEXT = "TEXT"
    STORY = "STORY"
    CHARACTER = "CHARACTER"
    LOCATION = "LOCATION"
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
    # Legacy pipeline types
    IDEA = "idea"
    OUTLINE = "outline"
    SCREENPLAY = "screenplay"
    SHOT_LIST = "shot_list"
    STORYBOARD_SET = "storyboard_set"
    CLIP = "clip"
    EXPORT_PACK = "export_pack"
    STYLE_BIBLE = "style_bible"


class TrackType(str, Enum):
    VIDEO = "VIDEO"
    DIALOGUE = "DIALOGUE"
    NARRATION = "NARRATION"
    MUSIC = "MUSIC"
    SFX = "SFX"
    SUBTITLE = "SUBTITLE"


class PublicationPlatform(str, Enum):
    YOUTUBE = "YOUTUBE"
    TIKTOK = "TIKTOK"
    INSTAGRAM = "INSTAGRAM"
    OTHER = "OTHER"


class PublicationStatus(str, Enum):
    DRAFT = "DRAFT"
    QUEUED = "QUEUED"
    PUBLISHING = "PUBLISHING"
    PUBLISHED = "PUBLISHED"
    FAILED = "FAILED"


class DomainEventType(str, Enum):
    PROJECT_CREATED = "PROJECT_CREATED"
    STORY_UPDATED = "STORY_UPDATED"
    CHARACTER_CREATED = "CHARACTER_CREATED"
    CHARACTER_UPDATED = "CHARACTER_UPDATED"
    SCENE_CREATED = "SCENE_CREATED"
    SHOT_CREATED = "SHOT_CREATED"
    ASSET_CREATED = "ASSET_CREATED"
    GENERATION_STARTED = "GENERATION_STARTED"
    GENERATION_COMPLETED = "GENERATION_COMPLETED"
    TIMELINE_UPDATED = "TIMELINE_UPDATED"
    EXPORT_COMPLETED = "EXPORT_COMPLETED"
    PUBLICATION_COMPLETED = "PUBLICATION_COMPLETED"
    SUGGESTION_CREATED = "SUGGESTION_CREATED"
    MESSAGE_CREATED = "MESSAGE_CREATED"


class WorldEntityKind(str, Enum):
    COUNTRY = "COUNTRY"
    CITY = "CITY"
    KINGDOM = "KINGDOM"
    ORGANIZATION = "ORGANIZATION"
    CULTURE = "CULTURE"
    SPECIES = "SPECIES"
    RELIGION = "RELIGION"
    TECHNOLOGY = "TECHNOLOGY"
    MAGIC_SYSTEM = "MAGIC_SYSTEM"
    HISTORICAL_EVENT = "HISTORICAL_EVENT"
    OTHER = "OTHER"
