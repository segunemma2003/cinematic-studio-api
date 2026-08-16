"""
Worker entrypoints for Step Functions / SQS.

In production, Lambda or ECS tasks call these with a job_id.
Locally, GenerationService/ExportService run inline when SFN is unset.
"""

from __future__ import annotations

import asyncio
from typing import Any

from app.db.session import AsyncSessionLocal
from app.services.export_service import ExportService
from app.services.generation_service import GenerationService


async def handle_job_event(event: dict[str, Any]) -> dict[str, Any]:
    job_id = event["job_id"]
    stage = event.get("stage")
    async with AsyncSessionLocal() as db:
        if stage == "storyboard":
            job = await GenerationService(db).run_storyboard_job(job_id)
        elif stage == "video":
            job = await GenerationService(db).run_video_job(job_id)
        elif stage == "export":
            job = await ExportService(db).run_export_job(job_id)
        else:
            raise ValueError(f"Unknown stage: {stage}")
        return {
            "job_id": job.id,
            "status": job.status,
            "progress": job.progress,
            "result": job.result_payload,
        }


def lambda_handler(event, context):
    return asyncio.get_event_loop().run_until_complete(handle_job_event(event))
