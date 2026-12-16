"""User preferences endpoints (theme persistence)."""

from __future__ import annotations

from typing import Literal
from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.auth import UserProfileResponse, _to_profile_response
from app.core.auth import get_current_user
from app.db.models import User
from app.db.session import get_db

router = APIRouter(prefix="/api/users", tags=["users"])


class UpdatePreferencesRequest(BaseModel):
    theme_preference: Literal["light", "dark"] | None = None


@router.patch("/me/preferences", response_model=UserProfileResponse)
async def update_my_preferences(
    body: UpdatePreferencesRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> UserProfileResponse:
    if body.theme_preference is not None:
        current_user.theme_preference = body.theme_preference
    await db.commit()
    await db.refresh(current_user)
    return _to_profile_response(current_user)
