# Invox

GST invoice service. FastAPI stores distributors and versioned invoices, renders a LaTeX template, compiles a PDF, and uploads it to Cloudflare R2 (MinIO locally).

## Run locally

```bash
cp .env.example .env
uv sync
uv run uvicorn app.main:app --host 0.0.0.0 --port 7860 --reload
```

`GET /health` returns `{"status": "ok"}`.

Python 3.11+ is required. The container image uses 3.11 so it can run on Hugging Face Spaces (`PORT`, default 7860).

## Docker

```bash
docker compose up --build
```

Compose starts the app, Postgres 16, and MinIO as a local R2 stand-in. The MinIO console is on port 9001 (`minioadmin` / `minioadmin`). The app listens on port 7860.

## Layout

HTTP routes live in `app/api` (JSON) and `app/web` (HTMX HTML). Database models are under `app/db`. Tax math, amount-in-words, and template names live in `app/domain` with no I/O. PDF rendering and R2 uploads live in `app/services`. Those modules are stubs until the feature work lands.

Alembic is wired for async migrations (`alembic upgrade head`) once model columns exist.
