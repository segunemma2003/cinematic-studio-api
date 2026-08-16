"""Credit / usage tracking."""

from __future__ import annotations

from typing import Any, Optional

from fastapi import HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import AIUsage, User


class CostService:
    def __init__(self, db: AsyncSession):
        self.db = db

    async def charge(
        self,
        user: User,
        *,
        credits: int,
        operation: str,
        provider: str,
        model: Optional[str] = None,
        project_id: Optional[str] = None,
        tokens_in: int = 0,
        tokens_out: int = 0,
        latency_ms: Optional[int] = None,
        metadata: Optional[dict[str, Any]] = None,
        confirm_expensive: bool = False,
        expensive_threshold: int = 25,
    ) -> None:
        if credits >= expensive_threshold and not confirm_expensive:
            raise HTTPException(
                status_code=402,
                detail={
                    "code": "CONFIRM_REQUIRED",
                    "message": f"This operation costs {credits} credits. Pass confirm=true to proceed.",
                    "credits": credits,
                },
            )
        if user.credits < credits:
            raise HTTPException(
                status_code=402,
                detail={"code": "INSUFFICIENT_CREDITS", "credits": user.credits, "required": credits},
            )
        user.credits -= credits
        self.db.add(
            AIUsage(
                user_id=user.id,
                project_id=project_id,
                provider=provider,
                model=model,
                operation=operation,
                tokens_in=tokens_in,
                tokens_out=tokens_out,
                cost_credits=credits,
                latency_ms=latency_ms,
                metadata_json=metadata or {},
            )
        )
        await self.db.commit()
        await self.db.refresh(user)
