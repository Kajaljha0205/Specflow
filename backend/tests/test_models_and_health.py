"""Tests for all 8 core ORM entities, constraints, and GET /api/health."""

from __future__ import annotations

from decimal import Decimal
import pytest
from httpx import AsyncClient
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import CryptoVault
from app.db.models import (
    CredentialProvider,
    EncryptedCredentials,
    MockupVersion,
    PRDVersion,
    PresentationVersion,
    Project,
    TaskBatchVersion,
    UsageLog,
    User,
)


async def test_health_endpoint_returns_200_connected(api_client: AsyncClient) -> None:
    resp = await api_client.get("/api/health")
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "ok"
    assert body["database"] == "connected"
    assert "version" in body


async def test_all_eight_core_entities_persist_and_enforce_uniqueness(
    async_session: AsyncSession,
) -> None:
    vault = CryptoVault()

    user = User(
        user_id="google-sub-123",
        email="pm@example.com",
        display_name="Kajal Jha",
        theme_preference="dark",
        granted_oauth_scopes=["openid", "email", "profile"],
    )
    async_session.add(user)
    await async_session.flush()

    cred = EncryptedCredentials(
        user_id=user.user_id,
        provider=CredentialProvider.GEMINI,
        encrypted_secret=vault.encrypt("AIzaSyTestKey1234567890", aad=f"{user.user_id}:gemini"),
        metadata_json={"masked": "AIza••••••••7890"},
    )
    project = Project(user_id=user.user_id, name="Checkout Flow v2")
    async_session.add_all([cred, project])
    await async_session.flush()

    prd = PRDVersion(
        project_id=project.project_id,
        version_number=1,
        chat_history=[{"role": "user", "content": "Draft checkout PRD"}],
        content_markdown="# Checkout Flow v2\n## 1. Overview\nSingle-page checkout.",
        model_used="gemini-2.5-pro",
    )
    async_session.add(prd)
    await async_session.flush()

    mockup = MockupVersion(
        project_id=project.project_id,
        prd_version_id=prd.version_id,
        version_number=1,
        chat_history=[],
        html_content="<html><body><div data-screen-id='cart'>Cart</div></body></html>",
        screen_list_json=[{"id": "cart", "title": "Cart Summary"}],
        model_used="gemini-2.5-pro",
    )
    async_session.add(mockup)
    await async_session.flush()

    tasks = TaskBatchVersion(
        project_id=project.project_id,
        prd_version_id=prd.version_id,
        mockup_id=mockup.mockup_id,
        version_number=1,
        chat_history=[],
        tasks_json={"epics": [{"id": "EP-1", "title": "Guest Checkout"}]},
        jira_sync_metadata=None,
        model_used="gemini-2.5-pro",
    )
    deck = PresentationVersion(
        project_id=project.project_id,
        prd_version_id=prd.version_id,
        version_number=1,
        chat_history=[],
        slides_json=[{"type": "title", "title": "Checkout Flow v2"}],
        export_status=None,
        model_used="gemini-2.5-pro",
    )
    usage = UsageLog(
        user_id=user.user_id,
        project_id=project.project_id,
        module="prd",
        provider="gemini",
        model_name="gemini-2.5-pro",
        input_tokens=1500,
        output_tokens=1100,
        estimated_cost_usd=Decimal("0.010400"),
    )
    async_session.add_all([tasks, deck, usage])
    await async_session.commit()

    # Duplicate (project_id, version_number) on PRDVersion must raise IntegrityError
    dup_prd = PRDVersion(
        project_id=project.project_id,
        version_number=1,
        chat_history=[],
        content_markdown="Duplicate v1",
        model_used="gemini-2.5-pro",
    )
    async_session.add(dup_prd)
    with pytest.raises(IntegrityError):
        await async_session.commit()
    await async_session.rollback()
