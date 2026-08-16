from __future__ import annotations

import json
from typing import Any, Optional
from uuid import uuid4

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.models import Artifact, ArtifactType, GenerationJob, JobStatus, JobType, User
from app.services.bedrock_client import BedrockClient, sfn_client
from app.services.project_service import ProjectService
from app.services.s3_service import S3Service


class GenerationService:
    def __init__(self, db: AsyncSession, bedrock: Optional[BedrockClient] = None):
        self.db = db
        self.bedrock = bedrock or BedrockClient()
        self.projects = ProjectService(db)
        self.s3 = S3Service()
        self.settings = get_settings()

    async def _create_job(
        self, project_id: str, job_type: str, input_payload: dict[str, Any]
    ) -> GenerationJob:
        job = GenerationJob(
            project_id=project_id,
            job_type=job_type,
            status=JobStatus.QUEUED.value,
            input_payload=input_payload,
        )
        self.db.add(job)
        await self.db.commit()
        await self.db.refresh(job)
        return job

    async def get_job(self, owner: User, job_id: str) -> GenerationJob:
        result = await self.db.execute(select(GenerationJob).where(GenerationJob.id == job_id))
        job = result.scalar_one_or_none()
        if not job:
            raise HTTPException(status_code=404, detail="Job not found")
        await self.projects.get_owned(owner, job.project_id)
        return job

    async def start_storyboard(
        self, owner: User, project_id: str, artifact_id: Optional[str] = None, options: Optional[dict] = None
    ) -> GenerationJob:
        project = await self.projects.get_owned(owner, project_id)
        options = options or {}
        shot_list = await self._resolve_shot_list(project_id, artifact_id)
        job = await self._create_job(
            project.id,
            JobType.STORYBOARD.value,
            {"shot_list_artifact_id": shot_list.id, "options": options},
        )
        await self._maybe_start_sfn(job, "storyboard")
        # Run inline generation for local/dev (also works when SFN not configured)
        return await self.run_storyboard_job(job.id)

    async def start_video(
        self, owner: User, project_id: str, artifact_id: Optional[str] = None, options: Optional[dict] = None
    ) -> GenerationJob:
        project = await self.projects.get_owned(owner, project_id)
        options = options or {}
        storyboard = await self._latest_artifact(project_id, ArtifactType.STORYBOARD_SET.value, artifact_id)
        job = await self._create_job(
            project.id,
            JobType.VIDEO.value,
            {"storyboard_artifact_id": storyboard.id if storyboard else None, "options": options},
        )
        await self._maybe_start_sfn(job, "video")
        return await self.run_video_job(job.id)

    async def run_storyboard_job(self, job_id: str) -> GenerationJob:
        result = await self.db.execute(select(GenerationJob).where(GenerationJob.id == job_id))
        job = result.scalar_one()
        job.status = JobStatus.RUNNING.value
        job.progress = 10
        await self.db.commit()

        shot_list_id = (job.input_payload or {}).get("shot_list_artifact_id")
        shot_list = await self._get_artifact(shot_list_id)
        shots = (shot_list.content or {}).get("shots") or []
        frames = []
        total = max(len(shots), 1)
        for i, shot in enumerate(shots):
            prompt = shot.get("prompt") or shot.get("camera") or f"Cinematic shot {i+1}"
            image_bytes = self.bedrock.generate_image(prompt)
            key = f"frames/{job.project_id}/{job.id}/shot-{i+1}.png"
            uri = self.s3.put_bytes(
                bucket=self.settings.s3_bucket_frames,
                key=key,
                body=image_bytes,
                content_type="image/png",
            )
            frames.append(
                {
                    "index": shot.get("index", i + 1),
                    "prompt": prompt,
                    "s3_uri": uri,
                    "duration_sec": shot.get("duration_sec", 6),
                }
            )
            job.progress = int(10 + (80 * (i + 1) / total))
            await self.db.commit()

        artifact = Artifact(
            project_id=job.project_id,
            type=ArtifactType.STORYBOARD_SET.value,
            version=await self._next_version(job.project_id, ArtifactType.STORYBOARD_SET.value),
            title="Storyboard Set",
            content={"frames": frames, "text": f"{len(frames)} storyboard frames"},
        )
        self.db.add(artifact)
        job.status = JobStatus.SUCCEEDED.value
        job.progress = 100
        job.result_payload = {"artifact_id": None, "frames": frames}
        await self.db.commit()
        await self.db.refresh(artifact)
        job.result_payload["artifact_id"] = artifact.id
        await self.db.commit()
        await self.db.refresh(job)
        return job

    async def run_video_job(self, job_id: str) -> GenerationJob:
        result = await self.db.execute(select(GenerationJob).where(GenerationJob.id == job_id))
        job = result.scalar_one()
        job.status = JobStatus.RUNNING.value
        job.progress = 15
        await self.db.commit()

        storyboard_id = (job.input_payload or {}).get("storyboard_artifact_id")
        storyboard = await self._get_artifact(storyboard_id) if storyboard_id else None
        frames = (storyboard.content or {}).get("frames") if storyboard else None
        if not frames:
            # Fall back to shot list prompts without images
            shot_list = await self._latest_artifact(job.project_id, ArtifactType.SHOT_LIST.value)
            frames = [
                {"prompt": s.get("prompt") or "cinematic shot", "s3_uri": None}
                for s in ((shot_list.content or {}).get("shots") if shot_list else [])[:5]
            ] or [{"prompt": "Cinematic short film opening shot", "s3_uri": None}]

        shots_payload = [
            {"text": f.get("prompt") or "cinematic shot", "image_s3_uri": f.get("s3_uri")}
            for f in frames[:10]
        ]
        output_uri = f"s3://{self.settings.s3_bucket_videos}/{job.project_id}/{job.id}/"
        invocation_arn = self.bedrock.start_video_job(shots=shots_payload, output_s3_uri=output_uri)
        job.external_job_id = invocation_arn
        job.progress = 55
        await self.db.commit()

        status = self.bedrock.get_async_invoke(invocation_arn)
        video_uri = (
            ((status.get("outputDataConfig") or {}).get("s3OutputDataConfig") or {}).get("s3Uri")
            or f"{output_uri}output.mp4"
        )
        artifact = Artifact(
            project_id=job.project_id,
            type=ArtifactType.CLIP.value,
            version=await self._next_version(job.project_id, ArtifactType.CLIP.value),
            title="Generated Clip",
            content={"shots": shots_payload, "text": "Nova Reel clip", "status": status.get("status")},
            s3_uri=video_uri,
        )
        self.db.add(artifact)
        job.status = JobStatus.SUCCEEDED.value
        job.progress = 100
        await self.db.commit()
        await self.db.refresh(artifact)
        job.result_payload = {"artifact_id": artifact.id, "s3_uri": video_uri, "invocation_arn": invocation_arn}
        await self.db.commit()
        await self.db.refresh(job)
        return job

    async def _maybe_start_sfn(self, job: GenerationJob, stage: str) -> None:
        arn = self.settings.step_functions_state_machine_arn
        if not arn:
            return
        try:
            sfn_client().start_execution(
                stateMachineArn=arn,
                name=f"{stage}-{job.id}"[:80],
                input=json.dumps({"job_id": job.id, "stage": stage, "project_id": job.project_id}),
            )
        except Exception:
            # Local/dev without IAM is fine; inline runner still executes
            pass

    async def _resolve_shot_list(self, project_id: str, artifact_id: Optional[str]) -> Artifact:
        artifact = await self._latest_artifact(project_id, ArtifactType.SHOT_LIST.value, artifact_id)
        if not artifact:
            raise HTTPException(status_code=400, detail="Generate a shot list before storyboards")
        return artifact

    async def _latest_artifact(
        self, project_id: str, artifact_type: str, artifact_id: Optional[str] = None
    ) -> Optional[Artifact]:
        if artifact_id:
            return await self._get_artifact(artifact_id)
        result = await self.db.execute(
            select(Artifact)
            .where(Artifact.project_id == project_id, Artifact.type == artifact_type)
            .order_by(Artifact.version.desc())
            .limit(1)
        )
        return result.scalar_one_or_none()

    async def _get_artifact(self, artifact_id: Optional[str]) -> Optional[Artifact]:
        if not artifact_id:
            return None
        result = await self.db.execute(select(Artifact).where(Artifact.id == artifact_id))
        return result.scalar_one_or_none()

    async def _next_version(self, project_id: str, artifact_type: str) -> int:
        from sqlalchemy import func

        result = await self.db.execute(
            select(func.coalesce(func.max(Artifact.version), 0)).where(
                Artifact.project_id == project_id, Artifact.type == artifact_type
            )
        )
        return int(result.scalar_one()) + 1
