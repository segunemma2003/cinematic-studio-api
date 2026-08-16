# Cinematic AI Studio API

FastAPI backend for a project-based cinematic short-film studio.

## Stack
- FastAPI + SQLAlchemy async + Postgres/pgvector
- Amazon Bedrock (Nova Pro, Titan Embeddings, Nova Canvas, Nova Reel)
- S3, Step Functions, MediaConvert, Cognito

## Quick start

```bash
cp .env.example .env
docker compose up --build
# API: http://localhost:8000
# OpenAPI: http://localhost:8000/docs
```

Local without Docker (Postgres+pgvector on 5433 via compose db only):

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
export DATABASE_URL=postgresql+asyncpg://postgres:postgres@localhost:5433/cinematic_studio
export AUTH_DISABLED=true
uvicorn app.main:app --reload
```

## Key endpoints
- `POST /api/v1/projects`
- `POST /api/v1/projects/{id}/chat` (RAG-grounded)
- `POST /api/v1/projects/{id}/generate/outline|screenplay|shot-list`
- `POST /api/v1/projects/{id}/generate/storyboard|video`
- `POST /api/v1/projects/{id}/exports`
- `POST /api/v1/projects/{id}/rag/ingest`
- `GET /api/v1/jobs/{id}`

With `AUTH_DISABLED=true`, requests use a built-in dev user (no Cognito required).
