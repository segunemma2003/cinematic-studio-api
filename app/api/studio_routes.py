"""Studio domain routes: story, characters, world, screenplay, timeline, publish, AI chat."""

from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.orchestrator import Orchestrator
from app.core.auth import get_current_user
from app.core.config import get_settings
from app.db.session import get_db
from app.media.pipeline import MediaPipeline
from app.models import Character, CharacterReference, Shot, ShotFrame, CreativeSuggestion, User
from app.providers.registry import get_providers
from app.schemas import (
    AssetOut,
    CanonPatch,
    CharacterCreate,
    CharacterLooksGenerateRequest,
    CharacterOut,
    CharacterReferenceOut,
    CharacterUpdate,
    ChatRequest,
    ChatResponse,
    DirectorCinematicRequest,
    EpisodeCreate,
    ImportTextRequest,
    TimelineTalkRequest,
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
    ShotFramesGenerateRequest,
    ShotFrameOut,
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
from app.services.canon_service import CanonService, apply_visual_bible
from app.services.director_service import DirectorService
from app.services.publishing_service import PublishingService
from app.services.story_service import (
    CharacterService,
    ContinuityService,
    LocationService,
    ScreenplayService,
    StoryService,
    WorldService,
)
from app.services.storyboard_service import StoryboardService
from app.services.timeline_service import AssetService, TimelineService

router = APIRouter()


def _public_asset_url(asset_id: str | None, url: str | None) -> str | None:
    if not asset_id:
        return url
    if not url or url.startswith("file:"):
        base = get_settings().api_public_base_url.rstrip("/")
        return f"{base}/api/v1/assets/{asset_id}/file"
    return url


def _character_out(character: Character, refs: list | None = None) -> CharacterOut:
    items = list(refs if refs is not None else (character.references or []))
    items.sort(key=lambda r: (r.created_at or 0, r.version or 0))
    ref_outs: list[CharacterReferenceOut] = []
    selected_id = None
    for ref in items:
        url = _public_asset_url(ref.asset_id, ref.url)
        if getattr(ref, "is_selected", False):
            selected_id = ref.id
        ref_outs.append(
            CharacterReferenceOut(
                id=ref.id,
                character_id=ref.character_id,
                asset_id=ref.asset_id,
                label=ref.label,
                prompt=ref.prompt,
                url=url,
                media_kind=getattr(ref, "media_kind", None) or "IMAGE",
                source=getattr(ref, "source", None) or "upload",
                is_selected=bool(getattr(ref, "is_selected", False)),
                version=ref.version,
                created_at=ref.created_at,
            )
        )
    return CharacterOut(
        id=character.id,
        project_id=character.project_id,
        name=character.name,
        age=character.age,
        personality=character.personality,
        background=character.background,
        motivation=character.motivation,
        goal=character.goal,
        fear=character.fear,
        strengths=character.strengths,
        weaknesses=character.weaknesses,
        arc=character.arc,
        appearance=character.appearance,
        clothing=character.clothing,
        voice=character.voice,
        references=ref_outs,
        selected_reference_id=selected_id,
        created_at=character.created_at,
        updated_at=character.updated_at,
    )


async def _load_character_out(db: AsyncSession, character: Character) -> CharacterOut:
    result = await db.execute(
        select(CharacterReference)
        .where(CharacterReference.character_id == character.id)
        .order_by(CharacterReference.created_at.asc())
    )
    return _character_out(character, list(result.scalars().all()))


def _shot_out(shot: Shot, frames: list[ShotFrame] | None = None) -> ShotOut:
    items = list(frames or [])
    frame_outs: list[ShotFrameOut] = []
    selected_id = None
    selected_url = None
    for frame in items:
        url = _public_asset_url(frame.asset_id, frame.url)
        if frame.is_selected:
            selected_id = frame.id
            selected_url = url
        frame_outs.append(
            ShotFrameOut(
                id=frame.id,
                shot_id=frame.shot_id,
                asset_id=frame.asset_id,
                label=frame.label,
                prompt=frame.prompt,
                url=url,
                source=frame.source,
                is_selected=bool(frame.is_selected),
                version=frame.version,
                created_at=frame.created_at,
            )
        )
    return ShotOut(
        id=shot.id,
        project_id=shot.project_id,
        title=shot.title,
        scene_id=shot.scene_id,
        number=shot.number,
        description=shot.description,
        shot_size=shot.shot_size,
        camera_movement=shot.camera_movement,
        lens=shot.lens,
        duration_sec=shot.duration_sec,
        lighting=shot.lighting,
        mood=shot.mood,
        camera_position=shot.camera_position,
        visual_prompt=shot.visual_prompt,
        asset_id=shot.asset_id,
        sort_order=shot.sort_order,
        frames=frame_outs,
        selected_frame_id=selected_id,
        selected_frame_url=selected_url,
        created_at=shot.created_at,
        updated_at=shot.updated_at,
    )


async def _load_shot_out(db: AsyncSession, shot: Shot) -> ShotOut:
    result = await db.execute(
        select(ShotFrame).where(ShotFrame.shot_id == shot.id).order_by(ShotFrame.created_at.asc())
    )
    return _shot_out(shot, list(result.scalars().all()))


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


@router.post(
    "/projects/{project_id}/story/versions/{version_id}/restore",
    response_model=StoryOut,
    tags=["Story"],
)
async def restore_story_version(
    project_id: str,
    version_id: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await StoryService(db).restore_version(user, project_id, version_id)


def _canon_response(snap: dict) -> dict:
    story = snap["story"]
    return {
        "project_id": snap["project_id"],
        "story": StoryOut.model_validate(story),
        "style_profile": snap["style_profile"],
        "locks": snap["locks"],
        "facts": [
            {
                "id": f.id,
                "key": f.key,
                "value": f.value,
                "status": f.status,
                "category": f.category,
            }
            for f in snap["facts"]
        ],
        "locked_looks": snap["locked_looks"],
        "locations": [LocationOut.model_validate(loc) for loc in snap["locations"]],
        "world": snap["world"],
        "locked_frames": snap["locked_frames"],
        "generation_context": snap["generation_context"],
    }


@router.get("/projects/{project_id}/canon", tags=["Canon"])
async def get_canon(
    project_id: str, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)
):
    snap = await CanonService(db).snapshot(user, project_id)
    return _canon_response(snap)


@router.patch("/projects/{project_id}/canon", tags=["Canon"])
async def patch_canon(
    project_id: str,
    payload: CanonPatch,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    data: dict = {}
    dumped = payload.model_dump(exclude_unset=True)
    if dumped.get("story"):
        data["story"] = dumped["story"]
    if dumped.get("style_profile") is not None:
        data["style_profile"] = dumped["style_profile"]
    if dumped.get("locks") is not None:
        data["locks"] = dumped["locks"]
    if dumped.get("facts") is not None:
        data["facts"] = dumped["facts"]
    snap = await CanonService(db).patch(user, project_id, data)
    return _canon_response(snap)


@router.post("/projects/{project_id}/director/cinematic", response_model=SuggestionOut, tags=["Director"])
async def make_cinematic(
    project_id: str,
    payload: DirectorCinematicRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await DirectorService(db).propose_cinematic(
        user, project_id, scene_id=payload.scene_id, text=payload.text
    )


@router.post("/projects/{project_id}/story-doctor", tags=["Director"])
async def story_doctor(
    project_id: str, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)
):
    from app.services.story_doctor import StoryDoctorService

    result = await StoryDoctorService(db).diagnose(user, project_id)
    sug = result["suggestion"]
    return {
        "id": sug.id,
        "suggestion_type": sug.suggestion_type,
        "title": sug.title,
        "body": sug.body,
        "payload": sug.payload,
        "status": sug.status,
        "issues": result["issues"],
        "created_at": sug.created_at,
        "updated_at": sug.updated_at,
        "project_id": project_id,
    }


@router.post("/projects/{project_id}/continuity/check", tags=["Story"])
async def check_continuity(
    project_id: str, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)
):
    from app.services.story_doctor import ContinuityEngine

    return await ContinuityEngine(db).analyze(user, project_id)


@router.post("/projects/{project_id}/timeline/talk", response_model=SuggestionOut, tags=["Studio"])
async def timeline_talk(
    project_id: str,
    payload: TimelineTalkRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    from app.services.timeline_talk import TimelineTalkService

    return await TimelineTalkService(db).propose(user, project_id, payload.instruction)


@router.post("/projects/{project_id}/import/text", tags=["Import"])
async def import_text(
    project_id: str,
    payload: ImportTextRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    from app.services.timeline_talk import ImportService

    try:
        result = await ImportService(db).import_text(user, project_id, payload.text)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return result


@router.get("/projects/{project_id}/characters", response_model=list[CharacterOut], tags=["Characters"])
async def list_characters(
    project_id: str, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)
):
    chars = await CharacterService(db).list(user, project_id)
    return [await _load_character_out(db, c) for c in chars]


@router.post("/projects/{project_id}/characters", response_model=CharacterOut, tags=["Characters"])
async def create_character(
    project_id: str,
    payload: CharacterCreate,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    character = await CharacterService(db).create(user, project_id, payload.model_dump())
    return await _load_character_out(db, character)


@router.patch("/projects/{project_id}/characters/{character_id}", response_model=CharacterOut, tags=["Characters"])
async def update_character(
    project_id: str,
    character_id: str,
    payload: CharacterUpdate,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    character = await CharacterService(db).update(
        user, project_id, character_id, payload.model_dump(exclude_unset=True)
    )
    return await _load_character_out(db, character)


@router.post(
    "/projects/{project_id}/characters/{character_id}/references/upload",
    response_model=CharacterOut,
    tags=["Characters"],
)
async def upload_character_reference(
    project_id: str,
    character_id: str,
    file: UploadFile = File(...),
    label: str = Form("upload"),
    select: bool = Form(True),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    data = await file.read()
    if not data:
        raise HTTPException(status_code=400, detail="Empty file")
    mime = file.content_type or "application/octet-stream"
    media_kind = "VIDEO" if mime.startswith("video/") else "IMAGE"
    if not (mime.startswith("image/") or mime.startswith("video/")):
        # Allow common extensions without mime
        name = (file.filename or "").lower()
        if name.endswith((".mp4", ".mov", ".webm", ".mkv")):
            media_kind = "VIDEO"
            mime = mime if mime.startswith("video/") else "video/mp4"
        elif name.endswith((".png", ".jpg", ".jpeg", ".webp", ".gif")):
            media_kind = "IMAGE"
            mime = mime if mime.startswith("image/") else "image/png"
        else:
            raise HTTPException(status_code=400, detail="Upload an image or video file")

    asset = await AssetService(db).create_from_bytes(
        user,
        project_id,
        asset_type=media_kind,
        data=data,
        mime_type=mime,
        prompt=f"Character reference upload: {file.filename or label}",
        provider="upload",
        metadata={"character_id": character_id, "filename": file.filename},
    )
    await CharacterService(db).add_reference(
        user,
        project_id,
        character_id,
        asset_id=asset.id,
        url=asset.url,
        prompt=asset.prompt,
        label=label or "upload",
        media_kind=media_kind,
        source="upload",
        select_as_primary=select,
    )
    character = await CharacterService(db).get(user, project_id, character_id)
    return await _load_character_out(db, character)


@router.post(
    "/projects/{project_id}/characters/{character_id}/references/generate",
    response_model=CharacterOut,
    tags=["Characters"],
)
async def generate_character_looks(
    project_id: str,
    character_id: str,
    payload: CharacterLooksGenerateRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    settings = get_settings()
    providers = get_providers()
    chars = CharacterService(db)
    character = await chars.get(user, project_id, character_id)
    style = await CanonService(db).style_profile(user, project_id)
    base_prompt = apply_visual_bible(
        payload.prompt
        or " ".join(
            filter(
                None,
                [
                    f"Character portrait of {character.name}",
                    character.age and f"age {character.age}",
                    character.appearance,
                    character.clothing,
                    character.personality and f"personality {character.personality}",
                    "cinematic lighting, film still",
                ],
            )
        ),
        style,
    )
    media_kind = (payload.media_kind or "IMAGE").upper()
    count = payload.count
    cost = settings.image_credit_cost * count
    await CostService(db).charge(
        user,
        credits=cost,
        operation="generate_character_looks",
        provider=providers.image.name,
        project_id=project_id,
        confirm_expensive=payload.confirm,
    )
    assets_svc = AssetService(db)
    for i in range(count):
        variant_prompt = f"{base_prompt} — look option {i + 1}"
        if media_kind == "VIDEO" and hasattr(providers.video, "generate_preview"):
            preview = providers.video.generate_preview(variant_prompt, width=480, height=640)
            data, mime, w, ht, provider = preview.data, preview.mime_type, preview.width, preview.height, providers.video.name
        else:
            img = providers.image.generate_image(variant_prompt, width=768, height=960)
            data, mime, w, ht, provider = img.data, img.mime_type, img.width, img.height, providers.image.name
        asset = await assets_svc.create_from_bytes(
            user,
            project_id,
            asset_type="IMAGE" if media_kind == "IMAGE" else "VIDEO",
            data=data,
            mime_type=mime,
            prompt=variant_prompt,
            provider=provider,
            width=w,
            height=ht,
            metadata={"character_id": character_id, "look_index": i + 1, "media_kind": media_kind},
        )
        await chars.add_reference(
            user,
            project_id,
            character_id,
            asset_id=asset.id,
            url=asset.url,
            prompt=variant_prompt,
            label=f"option-{i + 1}",
            media_kind=media_kind,
            source="generate",
            select_as_primary=False,
        )
    character = await chars.get(user, project_id, character_id)
    return await _load_character_out(db, character)


@router.post(
    "/projects/{project_id}/characters/{character_id}/references/{reference_id}/select",
    response_model=CharacterOut,
    tags=["Characters"],
)
async def select_character_reference(
    project_id: str,
    character_id: str,
    reference_id: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    character = await CharacterService(db).select_reference(user, project_id, character_id, reference_id)
    return await _load_character_out(db, character)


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
    shots = await ScreenplayService(db).list_shots(user, project_id, scene_id)
    return [await _load_shot_out(db, s) for s in shots]


@router.post("/projects/{project_id}/shots", response_model=ShotOut, tags=["Screenplay"])
async def create_shot(
    project_id: str,
    payload: ShotCreate,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    shot = await ScreenplayService(db).create_shot(user, project_id, payload.model_dump())
    return await _load_shot_out(db, shot)


@router.post("/projects/{project_id}/storyboard/bootstrap", response_model=list[ShotOut], tags=["Studio"])
async def bootstrap_storyboard(
    project_id: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    shots = await StoryboardService(db).bootstrap(user, project_id)
    return [await _load_shot_out(db, s) for s in shots]


@router.post(
    "/projects/{project_id}/shots/{shot_id}/frames/generate",
    response_model=ShotOut,
    tags=["Studio"],
)
async def generate_shot_frames(
    project_id: str,
    shot_id: str,
    payload: ShotFramesGenerateRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    shot = await StoryboardService(db).generate_frames(
        user,
        project_id,
        shot_id,
        count=payload.count,
        confirm=payload.confirm,
        prompt=payload.prompt,
    )
    return await _load_shot_out(db, shot)


@router.post(
    "/projects/{project_id}/shots/{shot_id}/frames/{frame_id}/select",
    response_model=ShotOut,
    tags=["Studio"],
)
async def select_shot_frame(
    project_id: str,
    shot_id: str,
    frame_id: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    shot = await StoryboardService(db).select_frame(user, project_id, shot_id, frame_id)
    return await _load_shot_out(db, shot)


@router.post(
    "/projects/{project_id}/shots/{shot_id}/to-timeline",
    tags=["Studio"],
)
async def place_shot_on_timeline(
    project_id: str,
    shot_id: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await StoryboardService(db).place_on_timeline(user, project_id, shot_id)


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


@router.get("/assets/{asset_id}/file", tags=["Assets"])
async def get_asset_file(
    asset_id: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Serve stored media bytes so browsers can display images/audio (file:// cannot)."""
    svc = AssetService(db)
    asset = await svc.get(user, asset_id)
    path = svc.absolute_path(asset)
    if not path.is_file():
        raise HTTPException(status_code=404, detail="Asset file missing on disk")
    media_type = asset.mime_type or "application/octet-stream"
    ext = {
        "image/png": ".png",
        "image/jpeg": ".jpg",
        "image/gif": ".gif",
        "image/webp": ".webp",
        "video/mp4": ".mp4",
        "audio/mpeg": ".mp3",
    }.get(media_type, "")
    return FileResponse(
        path,
        media_type=media_type,
        filename=f"{asset.id}{ext}",
        content_disposition_type="inline",
    )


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
    style = await CanonService(db).style_profile(user, project_id)
    prompt = apply_visual_bible(payload.prompt, style)
    img = providers.image.generate_image(prompt, width=payload.width, height=payload.height)
    return await AssetService(db).create_from_bytes(
        user,
        project_id,
        asset_type="IMAGE",
        data=img.data,
        mime_type=img.mime_type,
        prompt=prompt,
        provider=providers.image.name,
        width=img.width,
        height=img.height,
    )


@router.post("/projects/{project_id}/generate/clip", response_model=AssetOut, tags=["Generation"])
async def generate_clip(
    project_id: str,
    payload: ImageGenerateRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Mock-visible video preview (animated GIF) until a live video model is connected."""
    settings = get_settings()
    providers = get_providers()
    await CostService(db).charge(
        user,
        credits=settings.video_credit_cost,
        operation="generate_clip",
        provider=providers.video.name,
        project_id=project_id,
        confirm_expensive=payload.confirm,
    )
    style = await CanonService(db).style_profile(user, project_id)
    prompt = apply_visual_bible(payload.prompt, style)
    preview = providers.video.generate_preview(prompt)  # type: ignore[attr-defined]
    return await AssetService(db).create_from_bytes(
        user,
        project_id,
        asset_type="VIDEO",
        data=preview.data,
        mime_type=preview.mime_type,
        prompt=prompt,
        provider=providers.video.name,
        width=preview.width,
        height=preview.height,
        duration_sec=2.0,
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
    tags=["AI"],
)
async def suggestion_action(
    project_id: str,
    suggestion_id: str,
    payload: SuggestionAction,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    from app.ai.orchestrator import Orchestrator

    result = await Orchestrator(db).apply_suggestion(
        user, project_id, suggestion_id, action=payload.action
    )
    sug = result.get("suggestion") or {}
    return {
        "id": sug.get("id", suggestion_id),
        "project_id": project_id,
        "title": sug.get("title") or "Suggestion",
        "status": sug.get("status") or payload.action.upper(),
        "reply": result.get("reply"),
        "blocks": result.get("blocks") or [],
        "created": result.get("created") or [],
    }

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
