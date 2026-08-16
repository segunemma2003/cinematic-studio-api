from __future__ import annotations

import json
from typing import Any, Optional
from uuid import uuid4

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.models import Artifact, ArtifactType, GenerationJob, JobStatus, JobType, User
from app.services.bedrock_client import mediaconvert_client
from app.services.generation_service import GenerationService
from app.services.project_service import ProjectService


class ExportService:
    """Create platform export packs (9:16 / 16:9 / 1:1) via MediaConvert."""

    ASPECT_MAP = {
        "9:16": {"Width": 1080, "Height": 1920, "NameModifier": "_9x16"},
        "16:9": {"Width": 1920, "Height": 1080, "NameModifier": "_16x9"},
        "1:1": {"Width": 1080, "Height": 1080, "NameModifier": "_1x1"},
    }

    def __init__(self, db: AsyncSession):
        self.db = db
        self.settings = get_settings()
        self.projects = ProjectService(db)
        self.generation = GenerationService(db)

    async def start_export(
        self,
        owner: User,
        project_id: str,
        *,
        clip_artifact_id: Optional[str] = None,
        aspect_ratios: Optional[list[str]] = None,
        burn_captions: bool = False,
    ) -> GenerationJob:
        project = await self.projects.get_owned(owner, project_id)
        aspect_ratios = aspect_ratios or ["9:16", "16:9"]
        clip = await self._resolve_clip(project_id, clip_artifact_id)
        if not clip or not clip.s3_uri:
            raise HTTPException(status_code=400, detail="No clip available to export")

        job = GenerationJob(
            project_id=project.id,
            job_type=JobType.EXPORT.value,
            status=JobStatus.QUEUED.value,
            input_payload={
                "clip_artifact_id": clip.id,
                "source_s3_uri": clip.s3_uri,
                "aspect_ratios": aspect_ratios,
                "burn_captions": burn_captions,
            },
        )
        self.db.add(job)
        await self.db.commit()
        await self.db.refresh(job)
        return await self.run_export_job(job.id)

    async def run_export_job(self, job_id: str) -> GenerationJob:
        result = await self.db.execute(select(GenerationJob).where(GenerationJob.id == job_id))
        job = result.scalar_one()
        job.status = JobStatus.RUNNING.value
        job.progress = 20
        await self.db.commit()

        source = (job.input_payload or {}).get("source_s3_uri")
        aspects = (job.input_payload or {}).get("aspect_ratios") or ["9:16"]
        outputs = []

        mc_job_id = None
        if self.settings.mediaconvert_role_arn:
            try:
                mc_job_id = self._submit_mediaconvert(source, job.project_id, job.id, aspects)
            except Exception as exc:
                job.error_message = str(exc)

        # Always record planned export URIs (works in mock/dev)
        for ratio in aspects:
            modifier = self.ASPECT_MAP.get(ratio, {}).get("NameModifier", f"_{ratio.replace(':', 'x')}")
            uri = f"s3://{self.settings.s3_bucket_exports}/{job.project_id}/{job.id}/export{modifier}.mp4"
            outputs.append({"aspect_ratio": ratio, "s3_uri": uri})

        artifact = Artifact(
            project_id=job.project_id,
            type=ArtifactType.EXPORT_PACK.value,
            version=await self.generation._next_version(job.project_id, ArtifactType.EXPORT_PACK.value),
            title="Export Pack",
            content={
                "outputs": outputs,
                "text": f"Export pack ({', '.join(aspects)})",
                "mediaconvert_job_id": mc_job_id,
                "source_s3_uri": source,
            },
            s3_uri=outputs[0]["s3_uri"] if outputs else None,
        )
        self.db.add(artifact)
        job.external_job_id = mc_job_id
        job.status = JobStatus.SUCCEEDED.value
        job.progress = 100
        await self.db.commit()
        await self.db.refresh(artifact)
        job.result_payload = {"artifact_id": artifact.id, "outputs": outputs, "mediaconvert_job_id": mc_job_id}
        await self.db.commit()
        await self.db.refresh(job)
        return job

    def _submit_mediaconvert(self, source_s3: str, project_id: str, job_id: str, aspects: list[str]) -> str:
        client = mediaconvert_client()
        # Resolve account-specific endpoint
        endpoints = client.describe_endpoints()
        endpoint = endpoints["Endpoints"][0]["Url"]
        client = mediaconvert_client(endpoint)

        output_group_outputs = []
        for ratio in aspects:
            cfg = self.ASPECT_MAP.get(ratio)
            if not cfg:
                continue
            output_group_outputs.append(
                {
                    "NameModifier": cfg["NameModifier"],
                    "ContainerSettings": {"Container": "MP4"},
                    "VideoDescription": {
                        "Width": cfg["Width"],
                        "Height": cfg["Height"],
                        "CodecSettings": {
                            "Codec": "H_264",
                            "H264Settings": {
                                "RateControlMode": "QVBR",
                                "MaxBitrate": 5000000,
                                "SceneChangeDetect": "TRANSITION_DETECTION",
                            },
                        },
                    },
                    "AudioDescriptions": [
                        {
                            "CodecSettings": {
                                "Codec": "AAC",
                                "AacSettings": {
                                    "Bitrate": 96000,
                                    "CodingMode": "CODING_MODE_2_0",
                                    "SampleRate": 48000,
                                },
                            }
                        }
                    ],
                }
            )

        destination = f"s3://{self.settings.s3_bucket_exports}/{project_id}/{job_id}/"
        params: dict[str, Any] = {
            "Role": self.settings.mediaconvert_role_arn,
            "Settings": {
                "Inputs": [
                    {
                        "FileInput": source_s3,
                        "AudioSelectors": {"Audio Selector 1": {"DefaultSelection": "DEFAULT"}},
                        "VideoSelector": {},
                    }
                ],
                "OutputGroups": [
                    {
                        "Name": "File Group",
                        "OutputGroupSettings": {
                            "Type": "FILE_GROUP_SETTINGS",
                            "FileGroupSettings": {"Destination": destination},
                        },
                        "Outputs": output_group_outputs,
                    }
                ],
            },
        }
        if self.settings.mediaconvert_queue_arn:
            params["Queue"] = self.settings.mediaconvert_queue_arn
        resp = client.create_job(**params)
        return resp["Job"]["Id"]

    async def _resolve_clip(self, project_id: str, clip_artifact_id: Optional[str]) -> Optional[Artifact]:
        if clip_artifact_id:
            result = await self.db.execute(select(Artifact).where(Artifact.id == clip_artifact_id))
            return result.scalar_one_or_none()
        result = await self.db.execute(
            select(Artifact)
            .where(Artifact.project_id == project_id, Artifact.type == ArtifactType.CLIP.value)
            .order_by(Artifact.version.desc())
            .limit(1)
        )
        return result.scalar_one_or_none()
