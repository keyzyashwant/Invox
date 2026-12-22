"""FastAPI application factory, router registration, and process lifespan."""

from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from app.api.routes_auth import router as auth_router
from app.api.routes_distributors import router as distributors_router
from app.api.routes_invoices import router as invoices_router
from app.config import get_settings
from app.web.routes_pages import router as pages_router

STATIC_DIR = Path(__file__).resolve().parent / "static"


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Start and stop process-wide resources.

    The database engine and object-storage client are not opened yet.
    """
    yield


def create_app() -> FastAPI:
    """Build the FastAPI application and mount routers."""
    settings = get_settings()
    app = FastAPI(title=settings.app_name, lifespan=lifespan)
    app.include_router(auth_router)
    app.include_router(distributors_router)
    app.include_router(invoices_router)
    app.include_router(pages_router)

    @app.get("/health", tags=["health"])
    async def health() -> dict[str, str]:
        """Report process liveness."""
        return {"status": "ok"}

    if STATIC_DIR.is_dir():
        app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
    return app


app = create_app()
