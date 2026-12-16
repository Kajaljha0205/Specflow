"""Tests for Preferences, Project CRUD/IDOR isolation, BYOK Credentials, and Usage aggregation."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal
import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth import sign_payload
from app.core.config import get_settings
from app.db.models import EncryptedCredentials, UsageLog, User


async def _create_and_auth_user(
    async_session: AsyncSession, api_client: AsyncClient, user_id: str, email: str
) -> User:
    user = User(
        user_id=user_id,
        email=email,
        display_name=email.split("@")[0],
        theme_preference="light",
        granted_oauth_scopes=["openid", "email", "profile"],
    )
    async_session.add(user)
    await async_session.commit()

    settings = get_settings()
    token = sign_payload(
        {"sub": user_id},
        secret=settings.session_secret_key.get_secret_value(),
        ttl_seconds=3600,
    )
    api_client.cookies.set(settings.session_cookie_name, token)
    return user


async def test_preferences_theme_persistence(
    async_session: AsyncSession, api_client: AsyncClient
) -> None:
    await _create_and_auth_user(async_session, api_client, "u-theme", "theme@example.com")

    resp = await api_client.patch(
        "/api/users/me/preferences", json={"theme_preference": "dark"}
    )
    assert resp.status_code == 200
    assert resp.json()["theme_preference"] == "dark"

    me = await api_client.get("/api/auth/me")
    assert me.json()["theme_preference"] == "dark"


async def test_project_crud_and_cross_user_idor_isolation(
    async_session: AsyncSession, api_client: AsyncClient
) -> None:
    await _create_and_auth_user(async_session, api_client, "user-a", "a@example.com")

    created = await api_client.post("/api/projects", json={"name": "Checkout Flow v2"})
    assert created.status_code == 201
    proj_id = created.json()["project_id"]

    renamed = await api_client.patch(
        f"/api/projects/{proj_id}", json={"name": "Checkout Flow v3"}
    )
    assert renamed.status_code == 200
    assert renamed.json()["name"] == "Checkout Flow v3"

    # Switch to User B — must NOT see or rename User A's project
    await _create_and_auth_user(async_session, api_client, "user-b", "b@example.com")
    list_b = await api_client.get("/api/projects")
    assert list_b.status_code == 200
    assert list_b.json() == []

    idor_attempt = await api_client.patch(
        f"/api/projects/{proj_id}", json={"name": "Hacked"}
    )
    assert idor_attempt.status_code == 404

    # User B must NOT be able to delete User A's project
    idor_delete = await api_client.delete(f"/api/projects/{proj_id}")
    assert idor_delete.status_code == 404

    # User B can load the 4-module Sample Project and delete it cleanly
    sample_resp = await api_client.post("/api/projects/sample")
    assert sample_resp.status_code == 201
    sample_id = sample_resp.json()["project_id"]

    assert len((await api_client.get(f"/api/projects/{sample_id}/prds")).json()) == 2
    assert len((await api_client.get(f"/api/projects/{sample_id}/mockups")).json()) == 1
    assert len((await api_client.get(f"/api/projects/{sample_id}/tasks")).json()) == 1
    assert len((await api_client.get(f"/api/projects/{sample_id}/presentations")).json()) == 1

    assert (await api_client.delete(f"/api/projects/{sample_id}")).status_code == 204
    assert (await api_client.get("/api/projects")).json() == []


async def test_byok_credentials_encrypt_and_never_return_plaintext(
    async_session: AsyncSession, api_client: AsyncClient
) -> None:
    await _create_and_auth_user(async_session, api_client, "u-byok", "byok@example.com")
    raw_secret = "AIzaSySuperSecretGeminiKey9988"

    put_resp = await api_client.put(
        "/api/credentials/llm/gemini", json={"api_key": raw_secret}
    )
    assert put_resp.status_code == 200
    put_body = put_resp.json()
    assert put_body["configured"] is True
    assert put_body["masked_key"] == "AIza••••••••9988"
    assert raw_secret not in str(put_body)

    get_resp = await api_client.get("/api/credentials/llm")
    assert get_resp.status_code == 200
    assert raw_secret not in get_resp.text
    assert get_resp.json()["llm"]["gemini"]["configured"] is True
    assert get_resp.json()["llm"]["claude"]["configured"] is False

    # DB row must hold ciphertext, not plaintext
    row = (
        await async_session.execute(
            select(EncryptedCredentials).where(EncryptedCredentials.user_id == "u-byok")
        )
    ).scalar_one()
    assert raw_secret not in row.encrypted_secret

    # Delete removes key cleanly
    del_resp = await api_client.delete("/api/credentials/llm/gemini")
    assert del_resp.status_code == 204
    after = await api_client.get("/api/credentials/llm")
    assert after.json()["llm"]["gemini"]["configured"] is False


async def test_usage_aggregation_month_vs_all_time(
    async_session: AsyncSession, api_client: AsyncClient
) -> None:
    await _create_and_auth_user(async_session, api_client, "u-usage", "usage@example.com")

    now = datetime.now(timezone.utc)
    old_date = now - timedelta(days=75)

    async_session.add_all(
        [
            UsageLog(
                user_id="u-usage",
                module="prd",
                provider="gemini",
                model_name="gemini-2.5-pro",
                input_tokens=2000,
                output_tokens=1000,
                estimated_cost_usd=Decimal("0.012500"),
                created_at=now,
            ),
            UsageLog(
                user_id="u-usage",
                module="mockup",
                provider="claude",
                model_name="claude-3.7-sonnet",
                input_tokens=4000,
                output_tokens=2000,
                estimated_cost_usd=Decimal("0.042000"),
                created_at=old_date,
            ),
        ]
    )
    await async_session.commit()

    month_resp = await api_client.get("/api/usage?range=month")
    assert month_resp.status_code == 200
    m = month_resp.json()
    assert m["total_prompts"] == 1
    assert m["total_input_tokens"] == 2000
    assert m["by_provider"]["gemini"]["output_tokens"] == 1000
    assert m["by_provider"]["claude"]["prompts"] == 0

    all_resp = await api_client.get("/api/usage?range=all")
    assert all_resp.status_code == 200
    a = all_resp.json()
    assert a["total_prompts"] == 2
    assert a["total_input_tokens"] == 6000
    assert a["by_provider"]["claude"]["prompts"] == 1
    assert a["total_cost_usd"] == pytest.approx(0.0545, rel=1e-3)
