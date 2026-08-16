from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

import httpx
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jose import jwt
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.db.session import get_db
from app.models import User

security = HTTPBearer(auto_error=False)
_jwks_cache: dict | None = None


@dataclass
class AuthUser:
    id: str
    email: str
    cognito_sub: Optional[str] = None


async def _get_jwks() -> dict:
    global _jwks_cache
    settings = get_settings()
    if _jwks_cache:
        return _jwks_cache
    if not settings.cognito_issuer:
        return {"keys": []}
    url = f"{settings.cognito_issuer.rstrip('/')}/.well-known/jwks.json"
    async with httpx.AsyncClient(timeout=10) as client:
        resp = await client.get(url)
        resp.raise_for_status()
        _jwks_cache = resp.json()
        return _jwks_cache


async def _verify_cognito_token(token: str) -> dict:
    settings = get_settings()
    jwks = await _get_jwks()
    headers = jwt.get_unverified_header(token)
    kid = headers.get("kid")
    key = next((k for k in jwks.get("keys", []) if k.get("kid") == kid), None)
    if not key:
        raise HTTPException(status_code=401, detail="Invalid token key")
    return jwt.decode(
        token,
        key,
        algorithms=["RS256"],
        audience=settings.cognito_app_client_id or None,
        issuer=settings.cognito_issuer or None,
        options={"verify_aud": bool(settings.cognito_app_client_id)},
    )


async def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(security),
    db: AsyncSession = Depends(get_db),
) -> User:
    settings = get_settings()

    if settings.auth_disabled:
        result = await db.execute(select(User).where(User.id == settings.dev_user_id))
        user = result.scalar_one_or_none()
        if user:
            return user
        user = User(id=settings.dev_user_id, email=settings.dev_user_email, display_name="Dev User")
        db.add(user)
        await db.commit()
        await db.refresh(user)
        return user

    if not credentials:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Not authenticated")

    claims = await _verify_cognito_token(credentials.credentials)
    sub = claims.get("sub")
    email = claims.get("email") or f"{sub}@cognito.local"
    result = await db.execute(select(User).where(User.cognito_sub == sub))
    user = result.scalar_one_or_none()
    if user:
        return user
    user = User(cognito_sub=sub, email=email, display_name=claims.get("name"))
    db.add(user)
    await db.commit()
    await db.refresh(user)
    return user
