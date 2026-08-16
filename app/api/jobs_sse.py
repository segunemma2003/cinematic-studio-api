from fastapi import APIRouter, Depends
from sse_starlette.sse import EventSourceResponse
from sqlalchemy.ext.asyncio import AsyncSession
import asyncio
import json

from app.core.auth import get_current_user
from app.db.session import get_db
from app.models import User
from app.services.generation_service import GenerationService

router = APIRouter()


@router.get("/jobs/{job_id}/events", tags=["Jobs"])
async def job_events(
    job_id: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """SSE stream of job progress until terminal status."""

    async def event_generator():
        while True:
            job = await GenerationService(db).get_job(user, job_id)
            payload = {
                "id": job.id,
                "status": job.status,
                "progress": job.progress,
                "job_type": job.job_type,
                "result_payload": job.result_payload,
                "error_message": job.error_message,
            }
            yield {"event": "job", "data": json.dumps(payload)}
            if job.status in ("succeeded", "failed", "cancelled"):
                break
            await asyncio.sleep(1.5)

    return EventSourceResponse(event_generator())
