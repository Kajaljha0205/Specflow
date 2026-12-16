"""Google OAuth 2.0 (PKCE + incremental scopes), session & dev-login routes."""

from __future__ import annotations

import logging
import secrets
from urllib.parse import urlencode

import httpx
from fastapi import APIRouter, Cookie, Depends, HTTPException, Query, Response, status
from fastapi.responses import RedirectResponse
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth import (
    BASIC_LOGIN_SCOPES,
    GOOGLE_TOKEN_URL,
    GOOGLE_USERINFO_URL,
    INCREMENTAL_SCOPE_MAP,
    OAUTH_STATE_COOKIE,
    build_google_authorize_url,
    clear_session_cookie,
    generate_pkce_pair,
    get_current_user,
    set_session_cookie,
    sign_payload,
    verify_signed_payload,
)
from app.core.config import Settings, get_settings
from app.core.security import CryptoVault
from app.db.models import User
from app.db.session import get_db

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/auth", tags=["auth"])


class UserProfileResponse(BaseModel):
    user_id: str
    email: str
    display_name: str
    theme_preference: str
    granted_oauth_scopes: list[str]
    has_google_docs_scope: bool
    has_google_slides_scope: bool


class AuthConfigResponse(BaseModel):
    google_oauth_configured: bool
    dev_auth_bypass_enabled: bool


def _to_profile_response(user: User) -> UserProfileResponse:
    scopes = list(user.granted_oauth_scopes or [])
    return UserProfileResponse(
        user_id=user.user_id,
        email=user.email,
        display_name=user.display_name,
        theme_preference=user.theme_preference,
        granted_oauth_scopes=scopes,
        has_google_docs_scope=INCREMENTAL_SCOPE_MAP["docs"] in scopes,
        has_google_slides_scope=INCREMENTAL_SCOPE_MAP["slides"] in scopes,
    )


@router.get("/config", response_model=AuthConfigResponse)
async def auth_config() -> AuthConfigResponse:
    settings = get_settings()
    return AuthConfigResponse(
        google_oauth_configured=bool(
            settings.google_client_id and settings.google_client_secret.get_secret_value()
        ),
        dev_auth_bypass_enabled=bool(settings.dev_auth_bypass and not settings.is_production),
    )


@router.get("/google/login")
async def google_login() -> RedirectResponse:
    """Initiate Google OAuth 2.0 Authorization Code + PKCE flow (basic identity scopes only)."""
    settings = get_settings()
    if not settings.google_client_id or not settings.google_client_secret.get_secret_value():
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Google OAuth is not configured. Set GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET.",
        )

    state = secrets.token_urlsafe(24)
    code_verifier, code_challenge = generate_pkce_pair()

    auth_url = build_google_authorize_url(
        settings=settings,
        state=state,
        code_challenge=code_challenge,
        scopes=BASIC_LOGIN_SCOPES,
    )

    state_cookie_val = sign_payload(
        {
            "state": state,
            "code_verifier": code_verifier,
            "mode": "login",
            "return_to": "/workspace",
        },
        secret=settings.session_secret_key.get_secret_value(),
        ttl_seconds=600,
    )

    response = RedirectResponse(url=auth_url, status_code=status.HTTP_302_FOUND)
    response.set_cookie(
        key=OAUTH_STATE_COOKIE,
        value=state_cookie_val,
        max_age=600,
        httponly=True,
        secure=settings.is_production,
        samesite="lax",
        path="/",
    )
    return response


@router.get("/google/incremental")
async def google_incremental_consent(
    scope: str = Query(..., pattern="^(docs|slides)$"),
    return_to: str = Query(default="/workspace"),
    _current_user: User = Depends(get_current_user),
) -> RedirectResponse:
    """Request incremental Google Docs or Google Slides write scope only when needed."""
    settings = get_settings()
    if not settings.google_client_id or not settings.google_client_secret.get_secret_value():
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Google OAuth is not configured.",
        )

    safe_return = return_to if return_to.startswith("/") else "/workspace"
    state = secrets.token_urlsafe(24)
    code_verifier, code_challenge = generate_pkce_pair()

    auth_url = build_google_authorize_url(
        settings=settings,
        state=state,
        code_challenge=code_challenge,
        scopes=[*BASIC_LOGIN_SCOPES, INCREMENTAL_SCOPE_MAP[scope]],
        prompt="consent",
    )

    state_cookie_val = sign_payload(
        {
            "state": state,
            "code_verifier": code_verifier,
            "mode": "incremental",
            "target_scope": scope,
            "return_to": safe_return,
        },
        secret=settings.session_secret_key.get_secret_value(),
        ttl_seconds=600,
    )

    response = RedirectResponse(url=auth_url, status_code=status.HTTP_302_FOUND)
    response.set_cookie(
        key=OAUTH_STATE_COOKIE,
        value=state_cookie_val,
        max_age=600,
        httponly=True,
        secure=settings.is_production,
        samesite="lax",
        path="/",
    )
    return response


async def _exchange_google_code(
    *, code: str, code_verifier: str, settings: Settings
) -> tuple[dict, dict]:
    """Exchange authorization code for tokens and fetch OpenID userinfo."""
    async with httpx.AsyncClient(timeout=15.0) as client:
        token_resp = await client.post(
            GOOGLE_TOKEN_URL,
            data={
                "code": code,
                "client_id": settings.google_client_id,
                "client_secret": settings.google_client_secret.get_secret_value(),
                "redirect_uri": settings.google_redirect_uri,
                "grant_type": "authorization_code",
                "code_verifier": code_verifier,
            },
        )
        if token_resp.status_code != 200:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Failed to exchange Google OAuth code.",
            )
        token_data = token_resp.json()
        access_token = token_data.get("access_token")
        if not access_token:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Google OAuth did not return an access token.",
            )

        userinfo_resp = await client.get(
            GOOGLE_USERINFO_URL,
            headers={"Authorization": f"Bearer {access_token}"},
        )
        if userinfo_resp.status_code != 200:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Failed to fetch Google user profile.",
            )
        return token_data, userinfo_resp.json()


@router.get("/google/callback")
async def google_callback(
    code: str | None = Query(default=None),
    state: str | None = Query(default=None),
    error: str | None = Query(default=None),
    oauth_state_cookie: str | None = Cookie(default=None, alias=OAUTH_STATE_COOKIE),
    db: AsyncSession = Depends(get_db),
) -> RedirectResponse:
    """Handle Google OAuth 2.0 callback for both initial sign-in and incremental consent."""
    settings = get_settings()
    frontend_base = settings.frontend_origin.rstrip("/")

    if error:
        qs = urlencode({"auth_error": error})
        resp = RedirectResponse(url=f"{frontend_base}/?{qs}", status_code=status.HTTP_302_FOUND)
        resp.delete_cookie(OAUTH_STATE_COOKIE, path="/")
        return resp

    if not code or not state or not oauth_state_cookie:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="Missing OAuth state or code."
        )

    state_payload = verify_signed_payload(
        oauth_state_cookie, settings.session_secret_key.get_secret_value()
    )
    if not state_payload or state_payload.get("state") != state:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid or expired OAuth state."
        )

    token_data, userinfo = await _exchange_google_code(
        code=code,
        code_verifier=state_payload["code_verifier"],
        settings=settings,
    )

    user_sub = str(userinfo["sub"])
    email = str(userinfo["email"])
    display_name = str(userinfo.get("name") or email.split("@", 1)[0])
    returned_scopes = str(token_data.get("scope", "")).split()

    result = await db.execute(select(User).where(User.user_id == user_sub))
    user = result.scalar_one_or_none()

    vault = CryptoVault()
    refresh_token = token_data.get("refresh_token")

    if user is None:
        merged_scopes = sorted(set(BASIC_LOGIN_SCOPES) | set(returned_scopes))
        user = User(
            user_id=user_sub,
            email=email,
            display_name=display_name,
            theme_preference="light",
            granted_oauth_scopes=merged_scopes,
            encrypted_google_refresh_token=(
                vault.encrypt(refresh_token, aad=f"{user_sub}:google_refresh")
                if refresh_token
                else None
            ),
        )
        db.add(user)
    else:
        user.email = email
        user.display_name = display_name
        existing_scopes = set(user.granted_oauth_scopes or [])
        user.granted_oauth_scopes = sorted(existing_scopes | set(BASIC_LOGIN_SCOPES) | set(returned_scopes))
        if refresh_token:
            user.encrypted_google_refresh_token = vault.encrypt(
                refresh_token, aad=f"{user_sub}:google_refresh"
            )

    await db.commit()

    return_to = state_payload.get("return_to", "/workspace")
    safe_return = return_to if isinstance(return_to, str) and return_to.startswith("/") else "/workspace"
    token = sign_payload(
        {"sub": user.user_id},
        secret=settings.session_secret_key.get_secret_value(),
        ttl_seconds=settings.session_max_age_seconds,
    )
    redirect = RedirectResponse(
        url=f"{frontend_base}{safe_return}#session={token}",
        status_code=status.HTTP_302_FOUND,
    )
    redirect.delete_cookie(OAUTH_STATE_COOKIE, path="/")
    set_session_cookie(redirect, user.user_id, settings)
    return redirect


@router.post("/dev-login", response_model=UserProfileResponse)
async def dev_login(
    response: Response,
    db: AsyncSession = Depends(get_db),
) -> UserProfileResponse:
    """Local-dev convenience sign-in when DEV_AUTH_BYPASS=true (strictly blocked in production)."""
    settings = get_settings()
    if settings.is_production or not settings.dev_auth_bypass:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Dev auth bypass is disabled.",
        )

    dev_sub = "dev-google-sub-001"
    result = await db.execute(select(User).where(User.user_id == dev_sub))
    user = result.scalar_one_or_none()
    if user is None:
        user = User(
            user_id=dev_sub,
            email="pm.dev@local.test",
            display_name="Local PM (Dev)",
            theme_preference="light",
            granted_oauth_scopes=list(BASIC_LOGIN_SCOPES),
        )
        db.add(user)
        await db.commit()
        await db.refresh(user)

    set_session_cookie(response, user.user_id, settings)
    return _to_profile_response(user)


@router.get("/me", response_model=UserProfileResponse)
async def get_me(current_user: User = Depends(get_current_user)) -> UserProfileResponse:
    return _to_profile_response(current_user)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
async def logout(response: Response) -> Response:
    clear_session_cookie(response, get_settings())
    response.status_code = status.HTTP_204_NO_CONTENT
    return response
