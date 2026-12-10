"""Global FastAPI exception handlers mapping domain errors to HTTP statuses."""

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from anthracycline_monitor.domain import (
    DoseLimitExceededError,
    DuplicateResourceError,
    InvalidClinicalValueError,
    MissingBSAError,
    ResourceNotFoundError,
)


def register_exception_handlers(app: FastAPI) -> None:
    """Register centralized domain-to-HTTP exception mappings on the app."""

    @app.exception_handler(InvalidClinicalValueError)
    async def handle_invalid_value(
        _request: Request,
        exc: InvalidClinicalValueError,
    ) -> JSONResponse:
        return JSONResponse(status_code=400, content={"detail": str(exc)})

    @app.exception_handler(MissingBSAError)
    async def handle_missing_bsa(
        _request: Request,
        exc: MissingBSAError,
    ) -> JSONResponse:
        return JSONResponse(status_code=400, content={"detail": str(exc)})

    @app.exception_handler(ResourceNotFoundError)
    async def handle_not_found(
        _request: Request,
        exc: ResourceNotFoundError,
    ) -> JSONResponse:
        return JSONResponse(status_code=404, content={"detail": str(exc)})

    @app.exception_handler(DuplicateResourceError)
    async def handle_duplicate(
        _request: Request,
        exc: DuplicateResourceError,
    ) -> JSONResponse:
        return JSONResponse(status_code=409, content={"detail": str(exc)})

    @app.exception_handler(DoseLimitExceededError)
    async def handle_dose_limit(
        _request: Request,
        exc: DoseLimitExceededError,
    ) -> JSONResponse:
        return JSONResponse(status_code=409, content={"detail": str(exc)})
