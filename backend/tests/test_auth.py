"""Tests for Google OAuth 2.0 login, PKCE callback, incremental scopes, sessions, and logout."""

from __future__ import annotations

from urllib.parse import parse_qs, urlparse
import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api import auth as auth_api
from app.core.config import get_settings
from app.db.models import User


@pytest.fixture(autouse=True)
def _reset_settings_cache():
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


async def test_me_requires_authentication(api_client: AsyncClient) -> None:
    resp = await api_client.get("/api/auth/me")
    assert resp.status_code == 401


async def test_google_login_requests_basic_scopes_only_and_pkce(
    api_client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("GOOGLE_CLIENT_ID", "test-client-id.apps.googleusercontent.com")
    monkeypatch.setenv("GOOGLE_CLIENT_SECRET", "test-client-secret")
    get_settings.cache_clear()

    resp = await api_client.get("/api/auth/google/login", follow_redirects=False)
    assert resp.status_code == 302
    loc = resp.headers["location"]
    parsed = urlparse(loc)
    qs = parse_qs(parsed.query)

    assert parsed.netloc == "accounts.google.com"
    assert qs["scope"] == ["openid email profile"]
    assert qs["include_granted_scopes"] == ["true"]
    assert qs["code_challenge_method"] == ["S256"]
    assert "code_challenge" in qs and len(qs["code_challenge"][0]) > 20
    assert "pm_harness_oauth_state" in resp.cookies


async def test_google_callback_upserts_user_encrypts_refresh_token_and_sets_session(
    api_client: AsyncClient,
    async_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("GOOGLE_CLIENT_ID", "test-client-id")
    monkeypatch.setenv("GOOGLE_CLIENT_SECRET", "test-client-secret")
    get_settings.cache_clear()

    login_resp = await api_client.get("/api/auth/google/login", follow_redirects=False)
    state = parse_qs(urlparse(login_resp.headers["location"]).query)["state"][0]

    async def _fake_exchange(*, code: str, code_verifier: str, settings):
        assert code == "auth-code-xyz"
        assert len(code_verifier) > 20
        return (
            {
                "access_token": "ya29.fake-access",
                "refresh_token": "1//0g-fake-refresh-token-secret",
                "scope": "openid email profile",
            },
            {
                "sub": "google-sub-999",
                "email": "kajal@example.com",
                "name": "Kajal Jha",
            },
        )

    monkeypatch.setattr(auth_api, "_exchange_google_code", _fake_exchange)

    cb_resp = await api_client.get(
        f"/api/auth/google/callback?code=auth-code-xyz&state={state}",
        follow_redirects=False,
    )
    assert cb_resp.status_code == 302
    assert "/workspace#session=" in cb_resp.headers["location"]
    assert "pm_harness_session" in cb_resp.cookies

    # /api/auth/me returns profile without leaking refresh token
    me_resp = await api_client.get("/api/auth/me")
    assert me_resp.status_code == 200
    profile = me_resp.json()
    assert profile["email"] == "kajal@example.com"
    assert profile["has_google_docs_scope"] is False
    assert profile["has_google_slides_scope"] is False
    assert "refresh_token" not in profile

    # DB stores refresh token encrypted (never plaintext)
    user = (
        await async_session.execute(select(User).where(User.user_id == "google-sub-999"))
    ).scalar_one()
    assert user.encrypted_google_refresh_token is not None
    assert "1//0g-fake-refresh-token-secret" not in user.encrypted_google_refresh_token

    # Incremental consent requests Docs scope with include_granted_scopes=true
    inc_resp = await api_client.get(
        "/api/auth/google/incremental?scope=docs", follow_redirects=False
    )
    assert inc_resp.status_code == 302
    inc_qs = parse_qs(urlparse(inc_resp.headers["location"]).query)
    assert "https://www.googleapis.com/auth/documents" in inc_qs["scope"][0]
    assert inc_qs["include_granted_scopes"] == ["true"]

    # Logout clears session
    logout_resp = await api_client.post("/api/auth/logout")
    assert logout_resp.status_code == 204
    assert (await api_client.get("/api/auth/me")).status_code == 401


async def test_cancelled_oauth_redirects_with_error_query(api_client: AsyncClient) -> None:
    resp = await api_client.get(
        "/api/auth/google/callback?error=access_denied", follow_redirects=False
    )
    assert resp.status_code == 302
    assert "auth_error=access_denied" in resp.headers["location"]


async def test_dev_login_respects_bypass_flag_and_production_guard(
    api_client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("DEV_AUTH_BYPASS", "false")
    get_settings.cache_clear()
    assert (await api_client.post("/api/auth/dev-login")).status_code == 403

    monkeypatch.setenv("DEV_AUTH_BYPASS", "true")
    monkeypatch.setenv("ENVIRONMENT", "production")
    get_settings.cache_clear()
    assert (await api_client.post("/api/auth/dev-login")).status_code == 403

    monkeypatch.setenv("ENVIRONMENT", "development")
    get_settings.cache_clear()
    resp = await api_client.post("/api/auth/dev-login")
    assert resp.status_code == 200
    assert resp.json()["email"] == "pm.dev@local.test"
    assert (await api_client.get("/api/auth/me")).status_code == 200
