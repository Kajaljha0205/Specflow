"""Async SQLAlchemy 2.0 engine and session factory."""

from __future__ import annotations

from collections.abc import AsyncGenerator
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.orm import DeclarativeBase

from app.core.config import get_settings


class Base(DeclarativeBase):
    pass


def normalize_database_url(url: str) -> str:
    """Ensure Supabase / Render PostgreSQL URIs use asyncpg and strip Prisma-only query params."""
    if url.startswith("postgres://"):
        url = "postgresql+asyncpg://" + url[len("postgres://") :]
    elif url.startswith("postgresql://"):
        url = "postgresql+asyncpg://" + url[len("postgresql://") :]

    if url.startswith("postgresql+asyncpg://") and "?" in url:
        parts = urlsplit(url)
        filtered_qs = [
            (k, v)
            for k, v in parse_qsl(parts.query, keep_blank_values=True)
            if k.lower() not in ("pgbouncer", "connection_limit")
        ]
        url = urlunsplit(
            (parts.scheme, parts.netloc, parts.path, urlencode(filtered_qs), parts.fragment)
        )
    return url


def build_engine(database_url: str | None = None) -> AsyncEngine:
    url = normalize_database_url(database_url or get_settings().database_url)
    kwargs: dict[str, object] = {"pool_pre_ping": True}
    if url.startswith("sqlite"):
        kwargs.pop("pool_pre_ping", None)
    elif url.startswith("postgresql+asyncpg://"):
        # Required for Supabase PgBouncer transaction pooler (port 6543) & safe for direct connections
        kwargs["connect_args"] = {"statement_cache_size": 0}
    return create_async_engine(url, **kwargs)


engine = build_engine()
AsyncSessionLocal = async_sessionmaker(
    bind=engine,
    class_=AsyncSession,
    expire_on_commit=False,
    autoflush=False,
)


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    async with AsyncSessionLocal() as session:
        yield session
