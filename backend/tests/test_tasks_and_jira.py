"""Tests for Task Manager (zero-orphan validation, Summary-Only UI, full .xlsx) & Jira Cloud v3."""

from __future__ import annotations

import io
import json
import openpyxl
import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents import orchestrator as orch_mod
from app.agents.llm_client import BYOKLLMClient, LLMResponse
from app.agents.tasks_strategy import TasksStrategy
from app.api import tasks as tasks_api
from app.core.auth import sign_payload
from app.core.config import get_settings
from app.db.models import CredentialProvider, EncryptedCredentials, User
from app.services.jira_client import markdown_to_adf

VALID_TASKS_JSON = {
    "issues": [
        {
            "id": "EP-1",
            "issue_type": "Epic",
            "parent_id": "",
            "summary": "Checkout Core",
            "description": "Single-page checkout foundation.",
            "acceptance_criteria": "All child stories shipped.",
            "priority": "Critical",
            "story_points": None,
            "labels": ["Core"],
        },
        {
            "id": "ST-101",
            "issue_type": "Story",
            "parent_id": "EP-1",
            "summary": "Cart Summary UI",
            "description": "Responsive cart summary screen from mockup.",
            "acceptance_criteria": "Matches desktop and mobile breakpoints.",
            "priority": "High",
            "story_points": 5,
            "labels": ["UI • Mockup"],
        },
        {
            "id": "TK-1001",
            "issue_type": "Task",
            "parent_id": "ST-101",
            "summary": "Build quantity stepper component",
            "description": "Implement accessible +/- stepper updating subtotal.",
            "acceptance_criteria": "Unit tests verify min=1 and total recalculation.",
            "priority": "High",
            "story_points": None,
            "labels": ["Frontend"],
        },
        {
            "id": "TK-1002",
            "issue_type": "Task",
            "parent_id": "ST-101",
            "summary": "Wire subtotal & tax calculator",
            "description": "Compute live subtotal and tax estimates.",
            "acceptance_criteria": "Totals match backend calculation within $0.01.",
            "priority": "Medium",
            "story_points": None,
            "labels": ["Frontend"],
        },
    ]
}


class _MockTasksLLM(BYOKLLMClient):
    async def complete(self, *, provider, api_key, system_prompt, user_prompt, **kwargs):
        return LLMResponse(
            content=json.dumps(VALID_TASKS_JSON),
            provider=provider,
            model_name="gemini-3.5-flash",
            input_tokens=1600,
            output_tokens=1400,
        )


async def test_tasks_validator_rejects_orphans_and_empty_ac() -> None:
    strategy = TasksStrategy()
    llm = _MockTasksLLM()

    ok = await strategy.validate(
        output=json.dumps(VALID_TASKS_JSON),
        user_prompt="",
        context={},
        llm=llm,
        provider="gemini",
        api_key="k",
    )
    assert ok.passed is True

    bad = json.loads(json.dumps(VALID_TASKS_JSON))
    bad["issues"][2]["parent_id"] = "ST-999"  # orphan task
    bad["issues"][3]["acceptance_criteria"] = ""  # empty AC
    res = await strategy.validate(
        output=json.dumps(bad),
        user_prompt="",
        context={},
        llm=llm,
        provider="gemini",
        api_key="k",
    )
    assert res.passed is False
    assert any("Orphan Task" in e for e in res.errors)
    assert any("acceptance_criteria" in e for e in res.errors)


def test_markdown_to_adf_structure() -> None:
    adf = markdown_to_adf("Line 1\nLine 2", "AC item 1")
    assert adf["type"] == "doc"
    assert adf["version"] == 1
    assert any(b.get("type") == "heading" for b in adf["content"])


async def test_tasks_generation_summary_only_ui_full_xlsx_and_jira_sync(
    async_session: AsyncSession,
    api_client: AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    user = User(
        user_id="u-task-1",
        email="tasks@example.com",
        display_name="Task PM",
        theme_preference="light",
        granted_oauth_scopes=["openid", "email", "profile"],
    )
    async_session.add(user)
    await async_session.commit()

    settings = get_settings()
    token = sign_payload(
        {"sub": user.user_id},
        secret=settings.session_secret_key.get_secret_value(),
        ttl_seconds=3600,
    )
    api_client.cookies.set(settings.session_cookie_name, token)

    await api_client.put("/api/credentials/llm/gemini", json={"api_key": "AQ.ATaskKey12345"})
    proj_id = (await api_client.post("/api/projects", json={"name": "Checkout"})).json()[
        "project_id"
    ]

    monkeypatch.setattr(orch_mod, "BYOKLLMClient", lambda: _MockTasksLLM())
    gen = await api_client.post(
        f"/api/projects/{proj_id}/tasks/generate",
        json={"prompt": "Break down checkout", "provider": "gemini"},
    )
    assert gen.status_code == 200
    assert "event: complete" in gen.text

    # Summary-Only UI payload: Epics + Stories + task counts only
    batches = (await api_client.get(f"/api/projects/{proj_id}/tasks")).json()
    assert len(batches) == 1
    summary = batches[0]["summary"]
    assert summary["total_epics"] == 1
    assert summary["total_stories"] == 1
    assert summary["total_tasks"] == 2
    assert summary["total_points"] == 5
    assert "tasks" not in summary["epics"][0]["stories"][0]  # no granular task array inline

    # Full Excel (.xlsx) export contains ALL 4 rows (1 Epic + 1 Story + 2 granular Tasks)
    xlsx_resp = await api_client.get(f"/api/projects/{proj_id}/tasks/1/export/xlsx")
    assert xlsx_resp.status_code == 200
    wb = openpyxl.load_workbook(io.BytesIO(xlsx_resp.content))
    assert wb.sheetnames == ["Summary", "Jira Backlog"]
    ws = wb["Jira Backlog"]
    assert ws.max_row == 5  # 1 header + 4 issues
    issue_types = [ws.cell(r, 2).value for r in range(2, 6)]
    assert issue_types == ["Epic", "Story", "Task", "Task"]

    # Mocked Jira First-Time Connect + Encrypted Caching + Sync + Settings Disconnect
    async def _fake_verify(**kwargs):
        return {"accountId": "jira-1"}

    async def _fake_projects(**kwargs):
        return [{"key": "CHK", "name": "Checkout Platform"}, {"key": "CORE", "name": "Core"}]

    async def _fake_sync(**kwargs):
        return {
            "project_key": kwargs["jira_project_key"],
            "created_count": 4,
            "failed_count": 0,
            "issue_keys": {"EP-1": "CHK-1", "ST-101": "CHK-2", "TK-1001": "CHK-3", "TK-1002": "CHK-4"},
            "errors": [],
        }

    monkeypatch.setattr(tasks_api, "verify_jira_credentials", _fake_verify)
    monkeypatch.setattr(tasks_api, "fetch_jira_projects", _fake_projects)
    monkeypatch.setattr(tasks_api, "sync_task_batch_to_jira", _fake_sync)

    conn_resp = await api_client.post(
        "/api/integrations/jira/connect",
        json={
            "site_url": "acme.atlassian.net",
            "email": "tasks@example.com",
            "api_token": "ATATT3xSecretJiraToken999",
        },
    )
    assert conn_resp.status_code == 200
    assert conn_resp.json()["projects"][0]["key"] == "CHK"

    # Jira token stored encrypted in DB
    cred_row = (
        await async_session.execute(
            select(EncryptedCredentials).where(
                EncryptedCredentials.user_id == user.user_id,
                EncryptedCredentials.provider == CredentialProvider.JIRA,
            )
        )
    ).scalar_one()
    assert "ATATT3xSecretJiraToken999" not in cred_row.encrypted_secret

    # Returning user fetches cached Jira projects directly
    cached_proj = await api_client.get("/api/integrations/jira/projects")
    assert cached_proj.status_code == 200
    assert cached_proj.json()["last_project_key"] == "CHK"

    # Sync batch to Jira
    sync_resp = await api_client.post(
        f"/api/projects/{proj_id}/tasks/1/sync/jira",
        json={"jira_project_key": "CORE"},
    )
    assert sync_resp.status_code == 200
    assert sync_resp.json()["created_count"] == 4

    # Settings Disconnect clears cached Jira credentials
    assert (await api_client.delete("/api/credentials/jira")).status_code == 204
    assert (await api_client.get("/api/integrations/jira/projects")).status_code == 404
