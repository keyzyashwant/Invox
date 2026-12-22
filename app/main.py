"""FastAPI application factory, router registration, and process lifespan."""

from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from fastapi.staticfiles import StaticFiles
from sqlalchemy.exc import IntegrityError

from app.api.routes_auth import router as auth_router
from app.api.routes_distributors import router as distributors_router
from app.api.routes_invoices import router as invoices_router
from app.config import get_settings
from app.core.errors import (
    ConflictError,
    NotFoundError,
    ValidationError,
    compile_error_handler,
    conflict_handler,
    file_exists_handler,
    integrity_error_handler,
    invalid_request_handler,
    not_found_handler,
    validation_error_handler,
    value_error_handler,
)
from app.services.pdf_compiler import PdfCompileError
from app.web.routes_pages import router as pages_router

STATIC_DIR = Path(__file__).resolve().parent / "static"
ASSET_DIR = Path(__file__).resolve().parent / "templates" / "assets"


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
    app.add_exception_handler(RequestValidationError, invalid_request_handler)
    app.add_exception_handler(ValidationError, validation_error_handler)
    app.add_exception_handler(ValueError, value_error_handler)
    app.add_exception_handler(NotFoundError, not_found_handler)
    app.add_exception_handler(ConflictError, conflict_handler)
    app.add_exception_handler(FileExistsError, file_exists_handler)
    app.add_exception_handler(IntegrityError, integrity_error_handler)
    app.add_exception_handler(PdfCompileError, compile_error_handler)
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
    if ASSET_DIR.is_dir():
        app.mount(
            "/template-assets",
            StaticFiles(directory=ASSET_DIR),
            name="template-assets",
        )
    return app


app = create_app()
