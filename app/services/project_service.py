from __future__ import annotations

from typing import Optional

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Artifact, Project, User
from app.rag.service import RagService
from app.schemas import ArtifactCreate, ProjectCreate, ProjectUpdate


class ProjectService:
    def __init__(self, db: AsyncSession):
        self.db = db

    async def create(self, owner: User, payload: ProjectCreate) -> Project:
        data = payload.model_dump()
        from app.services.canon_service import default_style_profile, normalize_style_profile

        fmt = data.get("format") or "SHORT_FILM"
        style = normalize_style_profile(data.get("style_profile") or default_style_profile(fmt), fmt)
        project = Project(
            owner_id=owner.id,
            title=data["title"],
            genre=data.get("genre"),
            logline=data.get("logline"),
            platform_targets=data.get("platform_targets") or [],
            style_profile=style,
            project_type=data.get("project_type") or "ONE_OFF",
            format=fmt,
            premise=data.get("premise"),
            synopsis=data.get("synopsis"),
            theme=data.get("theme"),
            tone=data.get("tone"),
            audience=data.get("audience"),
            conflict=data.get("conflict"),
            stakes=data.get("stakes"),
        )
        self.db.add(project)
        await self.db.commit()
        await self.db.refresh(project)

        # Seed main story + timeline + conversation
        from app.models import Conversation, Story, Timeline, TimelineTrack
        from app.services.timeline_service import DEFAULT_TRACKS

        self.db.add(
            Story(
                project_id=project.id,
                title="Main Story",
                is_main=True,
                idea=project.premise or project.logline,
                premise=project.premise,
                logline=project.logline,
                synopsis=project.synopsis,
                genre=project.genre,
                theme=project.theme,
                tone=project.tone,
                audience=project.audience,
                conflict=project.conflict,
                stakes=project.stakes,
            )
        )
        timeline = Timeline(project_id=project.id, name="Main Timeline")
        self.db.add(timeline)
        await self.db.flush()
        for i, (track_type, name) in enumerate(DEFAULT_TRACKS):
            self.db.add(
                TimelineTrack(timeline_id=timeline.id, track_type=track_type, name=name, sort_order=i)
            )
        self.db.add(Conversation(project_id=project.id, title="Creative Chat", is_primary=True))
        await self.db.commit()

        # Seed RAG with initial idea
        seed = "\n".join(
            filter(
                None,
                [
                    f"Title: {project.title}",
                    f"Type: {project.project_type} / {project.format}",
                    f"Genre: {project.genre}" if project.genre else None,
                    f"Logline: {project.logline}" if project.logline else None,
                    f"Premise: {project.premise}" if project.premise else None,
                    f"Platforms: {', '.join(project.platform_targets or [])}",
                ],
            )
        )
        await RagService(self.db).ingest(
            project_id=project.id,
            content=seed,
            asset_type="note",
            memory_status="CANON",
            metadata={"source": "project_create", "status": "CANON"},
        )
        from app.services.events import EventBus

        await EventBus(self.db).emit("PROJECT_CREATED", project_id=project.id, payload={"title": project.title})
        return project

    async def list_for_user(self, owner: User) -> list[Project]:
        result = await self.db.execute(
            select(Project).where(Project.owner_id == owner.id).order_by(Project.updated_at.desc())
        )
        return list(result.scalars().all())

    async def get_owned(self, owner: User, project_id: str) -> Project:
        result = await self.db.execute(
            select(Project).where(Project.id == project_id, Project.owner_id == owner.id)
        )
        project = result.scalar_one_or_none()
        if not project:
            raise HTTPException(status_code=404, detail="Project not found")
        return project

    async def update(self, owner: User, project_id: str, payload: ProjectUpdate) -> Project:
        project = await self.get_owned(owner, project_id)
        data = payload.model_dump(exclude_unset=True)
        for key, value in data.items():
            setattr(project, key, value)
        await self.db.commit()
        await self.db.refresh(project)
        return project

    async def create_artifact(self, owner: User, project_id: str, payload: ArtifactCreate) -> Artifact:
        project = await self.get_owned(owner, project_id)
        version = await self._next_version(project.id, payload.type)
        artifact = Artifact(
            project_id=project.id,
            type=payload.type,
            version=version,
            title=payload.title,
            content=payload.content,
            s3_uri=payload.s3_uri,
            approved=payload.approved,
        )
        self.db.add(artifact)
        await self.db.commit()
        await self.db.refresh(artifact)

        if artifact.approved:
            await RagService(self.db).write_back_artifact(
                project_id=project.id,
                artifact_id=artifact.id,
                artifact_type=artifact.type,
                title=artifact.title,
                content=artifact.content or {},
            )
        return artifact

    async def list_artifacts(
        self, owner: User, project_id: str, artifact_type: Optional[str] = None
    ) -> list[Artifact]:
        await self.get_owned(owner, project_id)
        q = select(Artifact).where(Artifact.project_id == project_id).order_by(Artifact.created_at.desc())
        if artifact_type:
            q = q.where(Artifact.type == artifact_type)
        result = await self.db.execute(q)
        return list(result.scalars().all())

    async def approve_artifact(self, owner: User, project_id: str, artifact_id: str) -> Artifact:
        await self.get_owned(owner, project_id)
        result = await self.db.execute(
            select(Artifact).where(Artifact.id == artifact_id, Artifact.project_id == project_id)
        )
        artifact = result.scalar_one_or_none()
        if not artifact:
            raise HTTPException(status_code=404, detail="Artifact not found")
        artifact.approved = True
        await self.db.commit()
        await self.db.refresh(artifact)
        await RagService(self.db).write_back_artifact(
            project_id=project_id,
            artifact_id=artifact.id,
            artifact_type=artifact.type,
            title=artifact.title,
            content=artifact.content or {},
        )
        return artifact

    async def _next_version(self, project_id: str, artifact_type: str) -> int:
        result = await self.db.execute(
            select(func.coalesce(func.max(Artifact.version), 0)).where(
                Artifact.project_id == project_id, Artifact.type == artifact_type
            )
        )
        current = result.scalar_one()
        return int(current) + 1
