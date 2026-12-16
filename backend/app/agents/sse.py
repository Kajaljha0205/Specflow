"""Server-Sent Events (SSE) formatting and per-project generation lock."""

from __future__ import annotations

import asyncio
import json
from contextlib import asynccontextmanager
from typing import Any, AsyncIterator

from fastapi import HTTPException, status

_project_locks: dict[str, asyncio.Lock] = {}


def format_sse(event: str, data: dict[str, Any]) -> str:
    payload = json.dumps(data, ensure_ascii=False, default=str)
    return f"event: {event}\ndata: {payload}\n\n"


@asynccontextmanager
async def acquire_project_generation_lock(project_id: str) -> AsyncIterator[None]:
    """Prevent concurrent conflicting version writes on the same project (returns 409 if busy)."""
    lock = _project_locks.setdefault(project_id, asyncio.Lock())
    if lock.locked():
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A generation is already running for this project. Please wait for it to finish.",
        )
    async with lock:
        yield
