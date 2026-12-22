"""Domain exceptions and consistent HTTP error handlers."""

from fastapi import Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.exc import IntegrityError

from app.services.pdf_compiler import PdfCompileError


class InvoxError(Exception):
    """Base class for expected domain failures."""


class NotFoundError(InvoxError):
    """The requested record does not exist."""


class ConflictError(InvoxError):
    """The write conflicted with current state."""


class ValidationError(InvoxError):
    """A domain validation rule failed."""


def _error_response(code: str, message: str, status_code: int, details: object = None):
    body = {"error": {"code": code, "message": message}}
    if details is not None:
        body["error"]["details"] = details
    return JSONResponse(status_code=status_code, content=body)


async def invalid_request_handler(
    request: Request,
    error: RequestValidationError,
) -> JSONResponse:
    del request
    return _error_response(
        "validation_error",
        "Invalid request",
        422,
        jsonable_encoder(error.errors()),
    )


async def validation_error_handler(
    request: Request,
    error: ValidationError,
) -> JSONResponse:
    del request
    return _error_response("validation_error", str(error), 422)


async def value_error_handler(request: Request, error: ValueError) -> JSONResponse:
    del request
    return _error_response("validation_error", str(error), 422)


async def not_found_handler(request: Request, error: NotFoundError) -> JSONResponse:
    del request
    return _error_response("not_found", str(error), 404)


async def conflict_handler(request: Request, error: ConflictError) -> JSONResponse:
    del request
    return _error_response("conflict", str(error), 409)


async def file_exists_handler(request: Request, error: FileExistsError) -> JSONResponse:
    del request
    return _error_response("conflict", str(error), 409)


async def integrity_error_handler(
    request: Request,
    error: IntegrityError,
) -> JSONResponse:
    del request
    return _error_response("conflict", "Database constraint conflict", 409)


async def compile_error_handler(
    request: Request,
    error: PdfCompileError,
) -> JSONResponse:
    del request
    return _error_response("pdf_compile_error", str(error), 502)
