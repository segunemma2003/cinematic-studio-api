from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text

from app.api.routes import router
from app.api.jobs_sse import router as jobs_sse_router
from app.api.studio_routes import router as studio_router
from app.core.config import get_settings
from app.db.session import engine
from app.models import Base


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    if settings.app_env in ("local", "dev", "development"):
        # Optional pgvector — ignore if unavailable
        try:
            async with engine.begin() as conn:
                await conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
        except Exception:
            pass
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
            # Additive columns for local DBs created before these fields existed
            for stmt in (
                "ALTER TABLE character_references ADD COLUMN IF NOT EXISTS media_kind VARCHAR(40) DEFAULT 'IMAGE'",
                "ALTER TABLE character_references ADD COLUMN IF NOT EXISTS source VARCHAR(40) DEFAULT 'upload'",
                "ALTER TABLE character_references ADD COLUMN IF NOT EXISTS is_selected BOOLEAN DEFAULT FALSE",
            ):
                try:
                    await conn.execute(text(stmt))
                except Exception:
                    pass
    yield
    await engine.dispose()


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title=settings.app_name,
        version="0.2.0",
        description=(
            "Cinematic AI Studio API — Chat + Studio on shared project state, "
            "RAG memory, provider-agnostic generation, timeline, and publishing."
        ),
        lifespan=lifespan,
        openapi_tags=[
            {"name": "System", "description": "Health and diagnostics"},
            {"name": "Projects", "description": "Film / series projects"},
            {"name": "Artifacts", "description": "Versioned creative artifacts"},
            {"name": "Creative", "description": "Legacy writing pipeline"},
            {"name": "AI", "description": "Orchestrated creative chat + suggestions"},
            {"name": "Story", "description": "Story bible, versions, continuity"},
            {"name": "Characters", "description": "Characters and relationships"},
            {"name": "World", "description": "Locations and world entities"},
            {"name": "Screenplay", "description": "Episodes, scenes, shots"},
            {"name": "Studio", "description": "Timeline and production assembly"},
            {"name": "Assets", "description": "Media asset library"},
            {"name": "Generation", "description": "Image / voice / music generation"},
            {"name": "Visual", "description": "Storyboard and video generation"},
            {"name": "Export", "description": "Export packs"},
            {"name": "Publish", "description": "Social publishing"},
            {"name": "Jobs", "description": "Async generation jobs"},
            {"name": "RAG", "description": "Project memory ingest"},
            {"name": "Uploads", "description": "S3 / storage uploads"},
        ],
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list or ["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.include_router(router, prefix=settings.api_prefix)
    app.include_router(studio_router, prefix=settings.api_prefix)
    app.include_router(jobs_sse_router, prefix=settings.api_prefix)
    return app


app = create_app()
