"""Healthcheck endpoint verifying live database connectivity."""

from __future__ import annotations

import logging
from fastapi import APIRouter, Depends, Response, status
from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.db.session import get_db

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api", tags=["health"])


class HealthStatus(BaseModel):
    status: str
    database: str
    version: str


@router.get("/health", response_model=HealthStatus)
async def health_check(
    response: Response,
    db: AsyncSession = Depends(get_db),
) -> HealthStatus:
    settings = get_settings()
    try:
        await db.execute(text("SELECT 1"))
        return HealthStatus(
            status="ok",
            database="connected",
            version=settings.app_version,
        )
    except Exception:
        logger.exception("Database healthcheck failed")
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
        return HealthStatus(
            status="degraded",
            database="disconnected",
            version=settings.app_version,
        )
