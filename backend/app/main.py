"""PM Harness FastAPI application entrypoint."""

from __future__ import annotations

import logging
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.agents.llm_client import LLMClientError
from app.api.auth import router as auth_router
from app.api.credentials import router as credentials_router
from app.api.health import router as health_router
from app.api.mockups import router as mockups_router
from app.api.prds import router as prds_router
from app.api.presentations import router as presentations_router
from app.api.projects import router as projects_router
from app.api.tasks import router as tasks_router
from app.api.usage import router as usage_router
from app.api.users import router as users_router
from app.core.config import get_settings
from app.core.logging import configure_logging
from app.services.document_extractor import DocumentExtractionError

logger = logging.getLogger(__name__)


def create_app() -> FastAPI:
    settings = get_settings()
    configure_logging(settings.log_level)

    app = FastAPI(
        title=settings.app_name,
        version=settings.app_version,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=[settings.frontend_origin],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.exception_handler(LLMClientError)
    async def llm_client_error_handler(_request: Request, exc: LLMClientError) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content={
                "type": "about:blank",
                "title": exc.title,
                "status": exc.status_code,
                "detail": exc.detail,
            },
        )

    @app.exception_handler(DocumentExtractionError)
    async def document_extraction_error_handler(
        _request: Request, exc: DocumentExtractionError
    ) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content={
                "type": "about:blank",
                "title": exc.title,
                "status": exc.status_code,
                "detail": exc.detail,
            },
        )

    @app.exception_handler(Exception)
    async def unhandled_exception_handler(_request: Request, _exc: Exception) -> JSONResponse:
        logger.exception("Unhandled server exception")
        return JSONResponse(
            status_code=500,
            content={
                "type": "about:blank",
                "title": "Internal Server Error",
                "status": 500,
                "detail": "An unexpected error occurred.",
            },
        )

    app.include_router(health_router)
    app.include_router(auth_router)
    app.include_router(users_router)
    app.include_router(projects_router)
    app.include_router(prds_router)
    app.include_router(mockups_router)
    app.include_router(tasks_router)
    app.include_router(presentations_router)
    app.include_router(credentials_router)
    app.include_router(usage_router)
    return app


app = create_app()
