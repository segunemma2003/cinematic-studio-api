"""Background worker — polls queued generation jobs (local Redis-ready stub)."""

from __future__ import annotations

import asyncio
import logging
import time

from sqlalchemy import select

from app.db.session import AsyncSessionLocal
from app.models import GenerationJob, JobStatus
from app.services.generation_service import GenerationService

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("cinematic.worker")


async def process_once() -> int:
    async with AsyncSessionLocal() as db:
        result = await db.execute(
            select(GenerationJob)
            .where(GenerationJob.status == JobStatus.QUEUED.value)
            .order_by(GenerationJob.created_at.asc())
            .limit(5)
        )
        jobs = list(result.scalars().all())
        if not jobs:
            return 0
        service = GenerationService(db)
        for job in jobs:
            logger.info("Processing job %s type=%s", job.id, job.job_type)
            try:
                if job.job_type == "storyboard":
                    await service.run_storyboard_job(job.id)
                elif job.job_type == "video":
                    await service.run_video_job(job.id)
                else:
                    job.status = JobStatus.SUCCEEDED.value
                    job.progress = 100
                    job.result_payload = {**(job.result_payload or {}), "note": "noop worker"}
                    await db.commit()
            except Exception as exc:
                logger.exception("Job %s failed", job.id)
                job.status = JobStatus.FAILED.value
                job.error_message = str(exc)
                await db.commit()
        return len(jobs)


async def main() -> None:
    logger.info("Worker started")
    while True:
        try:
            n = await process_once()
            await asyncio.sleep(1 if n else 3)
        except Exception:
            logger.exception("Worker loop error")
            await asyncio.sleep(5)


if __name__ == "__main__":
    asyncio.run(main())
