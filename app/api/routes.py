from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth import get_current_user
from app.core.config import get_settings
from app.db.session import get_db
from app.models import User
from app.schemas import (
    ArtifactCreate,
    ArtifactOut,
    ChatRequest,
    ChatResponse,
    ExportRequest,
    GenerateRequest,
    HealthOut,
    JobOut,
    PresignUploadRequest,
    PresignUploadResponse,
    ProjectCreate,
    ProjectOut,
    ProjectUpdate,
    RagIngestRequest,
    RagIngestResponse,
)
from app.rag.service import RagService
from app.services.creative_service import CreativeService
from app.services.export_service import ExportService
from app.services.generation_service import GenerationService
from app.services.project_service import ProjectService
from app.services.s3_service import S3Service

router = APIRouter()


@router.get("/health", response_model=HealthOut, tags=["System"])
async def health():
    settings = get_settings()
    from app.media.pipeline import MediaPipeline
    from app.providers.registry import get_providers

    p = get_providers()
    return HealthOut(
        status="ok",
        app=settings.app_name,
        env=settings.app_env,
        providers={
            "llm": p.llm.name,
            "image": p.image.name,
            "video": p.video.name,
            "voice": p.voice.name,
            "music": p.music.name,
        },
        ffmpeg=MediaPipeline().available,
    )


@router.get("/projects", response_model=list[ProjectOut], tags=["Projects"])
async def list_projects(user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    return await ProjectService(db).list_for_user(user)


@router.post("/projects", response_model=ProjectOut, tags=["Projects"])
async def create_project(
    payload: ProjectCreate, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)
):
    return await ProjectService(db).create(user, payload)


@router.get("/projects/{project_id}", response_model=ProjectOut, tags=["Projects"])
async def get_project(
    project_id: str, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)
):
    return await ProjectService(db).get_owned(user, project_id)


@router.patch("/projects/{project_id}", response_model=ProjectOut, tags=["Projects"])
async def update_project(
    project_id: str,
    payload: ProjectUpdate,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await ProjectService(db).update(user, project_id, payload)


@router.post("/projects/{project_id}/artifacts", response_model=ArtifactOut, tags=["Artifacts"])
async def create_artifact(
    project_id: str,
    payload: ArtifactCreate,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await ProjectService(db).create_artifact(user, project_id, payload)


@router.get("/projects/{project_id}/artifacts", response_model=list[ArtifactOut], tags=["Artifacts"])
async def list_artifacts(
    project_id: str,
    type: str | None = None,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await ProjectService(db).list_artifacts(user, project_id, type)


@router.post(
    "/projects/{project_id}/artifacts/{artifact_id}/approve",
    response_model=ArtifactOut,
    tags=["Artifacts"],
)
async def approve_artifact(
    project_id: str,
    artifact_id: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await ProjectService(db).approve_artifact(user, project_id, artifact_id)


@router.post("/projects/{project_id}/chat", response_model=ChatResponse, tags=["Creative"])
async def chat(
    project_id: str,
    payload: ChatRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    # Prefer orchestrator (rich blocks + tools); falls back path is inside Orchestrator
    from app.ai.orchestrator import Orchestrator

    result = await Orchestrator(db).chat(
        user,
        project_id,
        payload.message,
        confirm_expensive=payload.confirm_expensive,
        persist=payload.persist,
    )
    return ChatResponse(**result)


@router.post("/projects/{project_id}/generate/outline", response_model=ArtifactOut, tags=["Creative"])
async def generate_outline(
    project_id: str,
    payload: GenerateRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    result = await CreativeService(db).generate_outline(user, project_id, payload.prompt)
    return result["artifact"]


@router.post("/projects/{project_id}/generate/screenplay", response_model=ArtifactOut, tags=["Creative"])
async def generate_screenplay(
    project_id: str,
    payload: GenerateRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    result = await CreativeService(db).generate_screenplay(user, project_id, payload.prompt)
    return result["artifact"]


@router.post("/projects/{project_id}/generate/shot-list", response_model=ArtifactOut, tags=["Creative"])
async def generate_shot_list(
    project_id: str,
    payload: GenerateRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    result = await CreativeService(db).generate_shot_list(user, project_id, payload.prompt)
    return result["artifact"]


@router.post("/projects/{project_id}/generate/storyboard", response_model=JobOut, tags=["Visual"])
async def generate_storyboard(
    project_id: str,
    payload: GenerateRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await GenerationService(db).start_storyboard(
        user, project_id, payload.artifact_id, payload.options
    )


@router.post("/projects/{project_id}/generate/video", response_model=JobOut, tags=["Visual"])
async def generate_video(
    project_id: str,
    payload: GenerateRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await GenerationService(db).start_video(user, project_id, payload.artifact_id, payload.options)


@router.post("/projects/{project_id}/exports", response_model=JobOut, tags=["Export"])
async def create_export(
    project_id: str,
    payload: ExportRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await ExportService(db).start_export(
        user,
        project_id,
        clip_artifact_id=payload.clip_artifact_id,
        aspect_ratios=payload.aspect_ratios,
        burn_captions=payload.burn_captions,
    )


@router.get("/jobs/{job_id}", response_model=JobOut, tags=["Jobs"])
async def get_job(job_id: str, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    return await GenerationService(db).get_job(user, job_id)


@router.post("/projects/{project_id}/rag/ingest", response_model=RagIngestResponse, tags=["RAG"])
async def rag_ingest(
    project_id: str,
    payload: RagIngestRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    await ProjectService(db).get_owned(user, project_id)
    ids = await RagService(db).ingest(
        project_id=project_id,
        content=payload.content,
        asset_type=payload.asset_type,
        source_artifact_id=payload.source_artifact_id,
        metadata=payload.metadata,
    )
    return RagIngestResponse(chunk_ids=ids, chunk_count=len(ids))


@router.post(
    "/projects/{project_id}/uploads/presign",
    response_model=PresignUploadResponse,
    tags=["Uploads"],
)
async def presign_upload(
    project_id: str,
    payload: PresignUploadRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    await ProjectService(db).get_owned(user, project_id)
    data = S3Service().presign_upload(
        filename=payload.filename,
        content_type=payload.content_type,
        purpose=payload.purpose,
        project_id=project_id,
    )
    return PresignUploadResponse(**data)
