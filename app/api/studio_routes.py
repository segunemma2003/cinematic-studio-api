"""Studio domain routes: story, characters, world, screenplay, timeline, publish, AI chat."""

from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.orchestrator import Orchestrator
from app.core.auth import get_current_user
from app.core.config import get_settings
from app.db.session import get_db
from app.media.pipeline import MediaPipeline
from app.models import CreativeSuggestion, User
from app.providers.registry import get_providers
from app.schemas import (
    AssetOut,
    CharacterCreate,
    CharacterOut,
    ChatRequest,
    ChatResponse,
    EpisodeCreate,
    EpisodeOut,
    ImageGenerateRequest,
    LocationCreate,
    LocationOut,
    MessageOut,
    MusicGenerateRequest,
    PublicationCreate,
    PublicationOut,
    PublishRequest,
    SceneCreate,
    SceneOut,
    ShotCreate,
    ShotOut,
    StoryBranchCreate,
    StoryOut,
    StoryUpdate,
    StoryVersionOut,
    SuggestionAction,
    SuggestionOut,
    TimelineClipCreate,
    TimelineClipOut,
    TimelineOut,
    VoiceGenerateRequest,
    WorldEntityCreate,
    WorldEntityOut,
)
from app.services.cost_service import CostService
from app.services.publishing_service import PublishingService
from app.services.story_service import (
    CharacterService,
    ContinuityService,
    LocationService,
    ScreenplayService,
    StoryService,
    WorldService,
)
from app.services.timeline_service import AssetService, TimelineService

router = APIRouter()


@router.get("/me", tags=["System"])
async def me(user: User = Depends(get_current_user)):
    return {
        "id": user.id,
        "email": user.email,
        "display_name": user.display_name,
        "credits": user.credits,
    }


@router.post("/projects/{project_id}/ai/chat", response_model=ChatResponse, tags=["AI"])
async def ai_chat(
    project_id: str,
    payload: ChatRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    result = await Orchestrator(db).chat(
        user,
        project_id,
        payload.message,
        confirm_expensive=payload.confirm_expensive,
        persist=payload.persist,
    )
    return ChatResponse(**result)


@router.get("/projects/{project_id}/messages", response_model=list[MessageOut], tags=["AI"])
async def list_messages(
    project_id: str, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)
):
    return await Orchestrator(db).list_messages(user, project_id)


@router.get("/projects/{project_id}/story", response_model=StoryOut, tags=["Story"])
async def get_story(
    project_id: str, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)
):
    return await StoryService(db).get_or_create_main_story(user, project_id)


@router.patch("/projects/{project_id}/story", response_model=StoryOut, tags=["Story"])
async def update_story(
    project_id: str,
    payload: StoryUpdate,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await StoryService(db).update_story(user, project_id, payload.model_dump(exclude_unset=True))


@router.post("/projects/{project_id}/story/branches", response_model=StoryVersionOut, tags=["Story"])
async def create_story_branch(
    project_id: str,
    payload: StoryBranchCreate,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await StoryService(db).create_branch(user, project_id, payload.label, payload.branch_name)


@router.get("/projects/{project_id}/story/versions", response_model=list[StoryVersionOut], tags=["Story"])
async def list_story_versions(
    project_id: str, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)
):
    return await StoryService(db).list_versions(user, project_id)


@router.get("/projects/{project_id}/characters", response_model=list[CharacterOut], tags=["Characters"])
async def list_characters(
    project_id: str, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)
):
    return await CharacterService(db).list(user, project_id)


@router.post("/projects/{project_id}/characters", response_model=CharacterOut, tags=["Characters"])
async def create_character(
    project_id: str,
    payload: CharacterCreate,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await CharacterService(db).create(user, project_id, payload.model_dump())


@router.patch("/projects/{project_id}/characters/{character_id}", response_model=CharacterOut, tags=["Characters"])
async def update_character(
    project_id: str,
    character_id: str,
    payload: CharacterCreate,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await CharacterService(db).update(user, project_id, character_id, payload.model_dump(exclude_unset=True))


@router.get("/projects/{project_id}/locations", response_model=list[LocationOut], tags=["World"])
async def list_locations(
    project_id: str, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)
):
    return await LocationService(db).list(user, project_id)


@router.post("/projects/{project_id}/locations", response_model=LocationOut, tags=["World"])
async def create_location(
    project_id: str,
    payload: LocationCreate,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await LocationService(db).create(user, project_id, payload.model_dump())


@router.get("/projects/{project_id}/world", response_model=list[WorldEntityOut], tags=["World"])
async def list_world(
    project_id: str, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)
):
    return await WorldService(db).list(user, project_id)


@router.post("/projects/{project_id}/world", response_model=WorldEntityOut, tags=["World"])
async def create_world_entity(
    project_id: str,
    payload: WorldEntityCreate,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await WorldService(db).create(user, project_id, payload.model_dump())


@router.get("/projects/{project_id}/episodes", response_model=list[EpisodeOut], tags=["Screenplay"])
async def list_episodes(
    project_id: str, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)
):
    return await ScreenplayService(db).list_episodes(user, project_id)


@router.post("/projects/{project_id}/episodes", response_model=EpisodeOut, tags=["Screenplay"])
async def create_episode(
    project_id: str,
    payload: EpisodeCreate,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await ScreenplayService(db).create_episode(user, project_id, **payload.model_dump())


@router.get("/projects/{project_id}/scenes", response_model=list[SceneOut], tags=["Screenplay"])
async def list_scenes(
    project_id: str, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)
):
    return await ScreenplayService(db).list_scenes(user, project_id)


@router.post("/projects/{project_id}/scenes", response_model=SceneOut, tags=["Screenplay"])
async def create_scene(
    project_id: str,
    payload: SceneCreate,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await ScreenplayService(db).create_scene(user, project_id, payload.model_dump())


@router.get("/projects/{project_id}/shots", response_model=list[ShotOut], tags=["Screenplay"])
async def list_shots(
    project_id: str,
    scene_id: str | None = None,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await ScreenplayService(db).list_shots(user, project_id, scene_id)


@router.post("/projects/{project_id}/shots", response_model=ShotOut, tags=["Screenplay"])
async def create_shot(
    project_id: str,
    payload: ShotCreate,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await ScreenplayService(db).create_shot(user, project_id, payload.model_dump())


@router.get("/projects/{project_id}/timeline", response_model=TimelineOut, tags=["Studio"])
async def get_timeline(
    project_id: str, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)
):
    return await TimelineService(db).get_or_create(user, project_id)


@router.post(
    "/projects/{project_id}/timeline/tracks/{track_id}/clips",
    response_model=TimelineClipOut,
    tags=["Studio"],
)
async def add_timeline_clip(
    project_id: str,
    track_id: str,
    payload: TimelineClipCreate,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await TimelineService(db).add_clip(user, project_id, track_id, payload.model_dump())


@router.patch(
    "/projects/{project_id}/timeline/clips/{clip_id}",
    response_model=TimelineClipOut,
    tags=["Studio"],
)
async def update_timeline_clip(
    project_id: str,
    clip_id: str,
    payload: TimelineClipCreate,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await TimelineService(db).update_clip(user, project_id, clip_id, payload.model_dump(exclude_unset=True))


@router.delete("/projects/{project_id}/timeline/clips/{clip_id}", tags=["Studio"])
async def delete_timeline_clip(
    project_id: str,
    clip_id: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    await TimelineService(db).delete_clip(user, project_id, clip_id)
    return {"ok": True}


@router.get("/projects/{project_id}/assets", response_model=list[AssetOut], tags=["Assets"])
async def list_assets(
    project_id: str,
    type: str | None = None,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await AssetService(db).list(user, project_id, type)


@router.post("/projects/{project_id}/generate/image", response_model=AssetOut, tags=["Generation"])
async def generate_image(
    project_id: str,
    payload: ImageGenerateRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    settings = get_settings()
    providers = get_providers()
    await CostService(db).charge(
        user,
        credits=settings.image_credit_cost,
        operation="generate_image",
        provider=providers.image.name,
        project_id=project_id,
        confirm_expensive=payload.confirm,
    )
    img = providers.image.generate_image(payload.prompt, width=payload.width, height=payload.height)
    return await AssetService(db).create_from_bytes(
        user,
        project_id,
        asset_type="IMAGE",
        data=img.data,
        mime_type=img.mime_type,
        prompt=payload.prompt,
        provider=providers.image.name,
        width=img.width,
        height=img.height,
    )


@router.post("/projects/{project_id}/generate/voice", response_model=AssetOut, tags=["Generation"])
async def generate_voice(
    project_id: str,
    payload: VoiceGenerateRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    settings = get_settings()
    providers = get_providers()
    await CostService(db).charge(
        user,
        credits=settings.voice_credit_cost,
        operation="generate_voice",
        provider=providers.voice.name,
        project_id=project_id,
        confirm_expensive=payload.confirm or True,
    )
    audio = providers.voice.generate_voice(payload.text, voice=payload.voice)
    return await AssetService(db).create_from_bytes(
        user,
        project_id,
        asset_type="VOICE",
        data=audio.data,
        mime_type=audio.mime_type,
        prompt=payload.text[:200],
        provider=providers.voice.name,
        duration_sec=audio.duration_sec,
    )


@router.post("/projects/{project_id}/generate/music", response_model=AssetOut, tags=["Generation"])
async def generate_music(
    project_id: str,
    payload: MusicGenerateRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    settings = get_settings()
    providers = get_providers()
    await CostService(db).charge(
        user,
        credits=settings.music_credit_cost,
        operation="generate_music",
        provider=providers.music.name,
        project_id=project_id,
        confirm_expensive=payload.confirm,
    )
    audio = providers.music.generate_music(payload.prompt, duration_sec=payload.duration_sec)
    return await AssetService(db).create_from_bytes(
        user,
        project_id,
        asset_type="MUSIC",
        data=audio.data,
        mime_type=audio.mime_type,
        prompt=payload.prompt,
        provider=providers.music.name,
        duration_sec=audio.duration_sec,
    )


@router.get("/projects/{project_id}/suggestions", response_model=list[SuggestionOut], tags=["AI"])
async def list_suggestions(
    project_id: str, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)
):
    from app.services.project_service import ProjectService

    await ProjectService(db).get_owned(user, project_id)
    result = await db.execute(
        select(CreativeSuggestion)
        .where(CreativeSuggestion.project_id == project_id)
        .order_by(CreativeSuggestion.created_at.desc())
    )
    return list(result.scalars().all())


@router.post(
    "/projects/{project_id}/suggestions/{suggestion_id}/action",
    response_model=SuggestionOut,
    tags=["AI"],
)
async def suggestion_action(
    project_id: str,
    suggestion_id: str,
    payload: SuggestionAction,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    from app.services.project_service import ProjectService

    await ProjectService(db).get_owned(user, project_id)
    result = await db.execute(
        select(CreativeSuggestion).where(
            CreativeSuggestion.id == suggestion_id, CreativeSuggestion.project_id == project_id
        )
    )
    sug = result.scalar_one_or_none()
    if not sug:
        from fastapi import HTTPException

        raise HTTPException(status_code=404, detail="Suggestion not found")
    action = payload.action.upper()
    mapping = {
        "ACCEPT": "ACCEPTED",
        "REJECT": "REJECTED",
        "MODIFY": "MODIFIED",
        "APPLY": "APPLIED",
    }
    sug.status = mapping.get(action, sug.status)
    if payload.payload:
        sug.payload = {**(sug.payload or {}), **payload.payload}
    await db.commit()
    await db.refresh(sug)
    return sug


@router.get("/projects/{project_id}/publications", response_model=list[PublicationOut], tags=["Publish"])
async def list_publications(
    project_id: str, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)
):
    return await PublishingService(db).list(user, project_id)


@router.post("/projects/{project_id}/publications", response_model=PublicationOut, tags=["Publish"])
async def create_publication(
    project_id: str,
    payload: PublicationCreate,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await PublishingService(db).create_draft(user, project_id, **payload.model_dump())


@router.post(
    "/projects/{project_id}/publications/{publication_id}/publish",
    response_model=PublicationOut,
    tags=["Publish"],
)
async def publish_now(
    project_id: str,
    publication_id: str,
    payload: PublishRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await PublishingService(db).publish(user, project_id, publication_id, payload.media_uri)


@router.post("/projects/{project_id}/social/clips", tags=["Publish"])
async def social_clips(
    project_id: str,
    count: int = 5,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    clips = await PublishingService(db).suggest_social_clips(user, project_id, count=count)
    return {"clips": clips}


@router.post("/projects/{project_id}/render/preview", tags=["Studio"])
async def render_preview(
    project_id: str, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)
):
    timeline = await TimelineService(db).get_or_create(user, project_id)
    # Collect labeled clip placeholders; real media concat when files exist
    inputs: list[str] = []
    for track in timeline.tracks:
        if track.track_type != "VIDEO":
            continue
        for clip in track.clips:
            if clip.asset_id:
                # resolve later via assets; for now pipeline accepts empty → mock
                pass
    result = MediaPipeline().concat_videos(inputs)
    return {"timeline_id": timeline.id, "render": result}


@router.get("/projects/{project_id}/continuity", tags=["Story"])
async def list_continuity(
    project_id: str, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)
):
    events = await ContinuityService(db).list_events(user, project_id)
    return {"events": [
        {
            "id": e.id,
            "title": e.title,
            "description": e.description,
            "event_type": e.event_type,
            "occurred_at_label": e.occurred_at_label,
            "sort_order": e.sort_order,
        }
        for e in events
    ]}
