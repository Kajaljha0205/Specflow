"""Task Manager API (Summary-Only UI, full .xlsx export) & Jira Cloud v3 Sync endpoints."""

from __future__ import annotations

import asyncio
import re
from datetime import datetime
from typing import Any, Literal

from fastapi import APIRouter, Depends, File, HTTPException, Response, UploadFile, status
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import desc, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.guardrails import check_input_guardrail
from app.agents.llm_client import LLMClientError, resolve_user_api_key
from app.agents.orchestrator import persist_usage_records, run_three_agent_pipeline
from app.agents.sse import acquire_project_generation_lock, format_sse
from app.agents.tasks_strategy import TasksStrategy, build_summary_view, parse_tasks_json
from app.api.projects import get_owned_project
from app.core.auth import get_current_user
from app.core.security import CryptoVault
from app.db.models import (
    CredentialProvider,
    EncryptedCredentials,
    MockupVersion,
    PRDVersion,
    Project,
    TaskBatchVersion,
    User,
)
from app.db.session import get_db
from app.services.document_extractor import extract_document_text
from app.services.jira_client import (
    JiraClientError,
    fetch_jira_projects,
    normalize_site_url,
    sync_task_batch_to_jira,
    verify_jira_credentials,
)
from app.services.tasks_export import export_tasks_xlsx

router = APIRouter(tags=["tasks"])


class TaskBatchSummaryResponse(BaseModel):
    batch_id: str
    project_id: str
    prd_version_id: str | None
    mockup_id: str | None
    uploaded_filename: str | None
    version_number: int
    model_used: str
    summary: dict[str, Any]
    jira_sync_metadata: dict[str, Any] | None
    chat_history: list[dict[str, Any]]
    created_at: datetime


class GenerateTasksRequest(BaseModel):
    prompt: str = Field(default="", max_length=12000)
    provider: Literal["gemini", "claude", "gpt"] = "gemini"
    prd_version_number: int | None = None
    mockup_version_number: int | None = None
    uploaded_filename: str | None = None
    uploaded_prd_text: str | None = None
    parent_batch_version: int | None = None


class JiraConnectRequest(BaseModel):
    site_url: str = Field(..., min_length=4, max_length=255)
    email: str = Field(..., min_length=3, max_length=255)
    api_token: str = Field(..., min_length=6, max_length=512)


class JiraSyncRequest(BaseModel):
    jira_project_key: str = Field(..., min_length=1, max_length=32)


def _to_summary_response(b: TaskBatchVersion) -> TaskBatchSummaryResponse:
    return TaskBatchSummaryResponse(
        batch_id=b.batch_id,
        project_id=b.project_id,
        prd_version_id=b.prd_version_id,
        mockup_id=b.mockup_id,
        uploaded_filename=b.uploaded_filename,
        version_number=b.version_number,
        model_used=b.model_used,
        summary=build_summary_view(b.tasks_json or {}),
        jira_sync_metadata=b.jira_sync_metadata,
        chat_history=list(b.chat_history or []),
        created_at=b.created_at,
    )


def _slugify(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-") or "tasks"


@router.get("/api/projects/{project_id}/tasks", response_model=list[TaskBatchSummaryResponse])
async def list_task_batches(
    project: Project = Depends(get_owned_project),
    db: AsyncSession = Depends(get_db),
) -> list[TaskBatchSummaryResponse]:
    result = await db.execute(
        select(TaskBatchVersion)
        .where(TaskBatchVersion.project_id == project.project_id)
        .order_by(desc(TaskBatchVersion.version_number))
    )
    return [_to_summary_response(b) for b in result.scalars().all()]


@router.post("/api/projects/{project_id}/tasks/upload-prd")
async def upload_prd_for_tasks(
    file: UploadFile = File(...),
    _project: Project = Depends(get_owned_project),
) -> dict[str, Any]:
    data = await file.read()
    extracted = extract_document_text(
        filename=file.filename or "prd.md",
        data=data,
        content_type=file.content_type,
    )
    return {
        "filename": extracted.filename,
        "extension": extracted.extension,
        "char_count": extracted.char_count,
        "extracted_text": extracted.text,
    }


@router.post("/api/projects/{project_id}/tasks/generate")
async def generate_tasks_stream(
    body: GenerateTasksRequest,
    project: Project = Depends(get_owned_project),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> StreamingResponse:
    """Run 3-agent pipeline via SSE, persist full tasks_json, return Summary-Only UI payload."""
    api_key = await resolve_user_api_key(
        db=db, user_id=current_user.user_id, provider=body.provider
    )
    guard = await check_input_guardrail(
        prompt=body.prompt, module="tasks", provider=body.provider, api_key=api_key
    )
    if not guard.allowed and guard.reply:
        async def quick_reply():
            yield format_sse("chat_reply", {"message": guard.reply})
        return StreamingResponse(quick_reply(), media_type="text/event-stream")

    prd_row: PRDVersion | None = None
    prd_markdown = body.uploaded_prd_text or ""
    if not prd_markdown and body.prd_version_number is not None:
        res = await db.execute(
            select(PRDVersion).where(
                PRDVersion.project_id == project.project_id,
                PRDVersion.version_number == body.prd_version_number,
            )
        )
        prd_row = res.scalar_one_or_none()
        if prd_row:
            prd_markdown = prd_row.content_markdown

    mockup_row: MockupVersion | None = None
    if body.mockup_version_number is not None:
        res = await db.execute(
            select(MockupVersion).where(
                MockupVersion.project_id == project.project_id,
                MockupVersion.version_number == body.mockup_version_number,
            )
        )
        mockup_row = res.scalar_one_or_none()

    prior_batch: TaskBatchVersion | None = None
    if body.parent_batch_version is not None:
        res = await db.execute(
            select(TaskBatchVersion).where(
                TaskBatchVersion.project_id == project.project_id,
                TaskBatchVersion.version_number == body.parent_batch_version,
            )
        )
        prior_batch = res.scalar_one_or_none()

    if not prd_markdown and not prior_batch and not body.prompt.strip():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Select a PRD version, upload a PRD file, or enter scope instructions first.",
        )

    async def event_stream():
        queue: asyncio.Queue[str | None] = asyncio.Queue()

        async def on_stage(event: str, data: dict[str, Any]) -> None:
            await queue.put(format_sse(event, data))

        async def run_job() -> None:
            try:
                async with acquire_project_generation_lock(project.project_id):
                    result = await run_three_agent_pipeline(
                        strategy=TasksStrategy(),
                        user_prompt=body.prompt,
                        context={
                            "project_name": project.name,
                            "prd_markdown": prd_markdown,
                            "mockup_screens": list(mockup_row.screen_list_json or []) if mockup_row else [],
                            "mockup_html": mockup_row.html_content if mockup_row else None,
                            "prior_tasks": prior_batch.tasks_json if prior_batch else None,
                        },
                        provider=body.provider,
                        api_key=api_key,
                        on_stage=on_stage,
                    )

                    parsed_json = parse_tasks_json(result.output) or {"issues": []}

                    max_ver = (
                        await db.execute(
                            select(func.coalesce(func.max(TaskBatchVersion.version_number), 0)).where(
                                TaskBatchVersion.project_id == project.project_id
                            )
                        )
                    ).scalar_one()
                    next_ver = int(max_ver) + 1

                    history = list(prior_batch.chat_history or []) if prior_batch else []
                    history.append(
                        {
                            "role": "user",
                            "prompt": body.prompt or "Initial Epic -> Story -> Task generation",
                            "version": next_ver,
                            "model": result.model_label,
                            "validation_passed": result.validation_passed,
                            "validation_errors": result.validation_errors,
                        }
                    )

                    new_batch = TaskBatchVersion(
                        project_id=project.project_id,
                        prd_version_id=prd_row.version_id if prd_row else (prior_batch.prd_version_id if prior_batch else None),
                        mockup_id=mockup_row.mockup_id if mockup_row else (prior_batch.mockup_id if prior_batch else None),
                        uploaded_filename=body.uploaded_filename,
                        version_number=next_ver,
                        chat_history=history,
                        tasks_json=parsed_json,
                        jira_sync_metadata=None,
                        model_used=result.model_label,
                    )
                    db.add(new_batch)
                    await persist_usage_records(
                        db=db,
                        user_id=current_user.user_id,
                        project_id=project.project_id,
                        module="tasks",
                        records=result.usage_records,
                    )
                    await db.commit()
                    await db.refresh(new_batch)

                    await queue.put(
                        format_sse(
                            "complete",
                            {
                                "version": _to_summary_response(new_batch).model_dump(mode="json"),
                                "validation_passed": result.validation_passed,
                                "best_effort_warning": result.best_effort_warning,
                                "validation_errors": result.validation_errors,
                                "retries_used": result.retries_used,
                            },
                        )
                    )
            except LLMClientError as exc:
                await queue.put(format_sse("error", {"status": exc.status_code, "detail": exc.detail}))
            except HTTPException as exc:
                await queue.put(format_sse("error", {"status": exc.status_code, "detail": str(exc.detail)}))
            except Exception as exc:
                await queue.put(format_sse("error", {"status": 500, "detail": f"Task generation failed: {exc}"}))
            finally:
                await queue.put(None)

        task = asyncio.create_task(run_job())
        try:
            while True:
                item = await queue.get()
                if item is None:
                    break
                yield item
        finally:
            await task

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.get("/api/projects/{project_id}/tasks/{version_number}/export/xlsx")
async def export_tasks_excel(
    version_number: int,
    project: Project = Depends(get_owned_project),
    db: AsyncSession = Depends(get_db),
) -> Response:
    result = await db.execute(
        select(TaskBatchVersion).where(
            TaskBatchVersion.project_id == project.project_id,
            TaskBatchVersion.version_number == version_number,
        )
    )
    batch = result.scalar_one_or_none()
    if batch is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Task batch not found")

    xlsx_bytes = export_tasks_xlsx(
        project_name=project.name,
        version_number=batch.version_number,
        tasks_payload=batch.tasks_json or {},
    )
    filename = f"{_slugify(project.name)}-tasks-v{batch.version_number}.xlsx"
    return Response(
        content=xlsx_bytes,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.post("/api/integrations/jira/connect")
async def connect_jira_account(
    body: JiraConnectRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Verify Jira Cloud credentials, encrypt at User level, and return live Jira projects."""
    site = normalize_site_url(body.site_url)
    try:
        await verify_jira_credentials(site_url=site, email=body.email, api_token=body.api_token)
        projects = await fetch_jira_projects(
            site_url=site, email=body.email, api_token=body.api_token
        )
    except JiraClientError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc

    vault = CryptoVault()
    encrypted = vault.encrypt(body.api_token.strip(), aad=f"{current_user.user_id}:jira")
    masked = vault.mask_secret(body.api_token)

    result = await db.execute(
        select(EncryptedCredentials).where(
            EncryptedCredentials.user_id == current_user.user_id,
            EncryptedCredentials.provider == CredentialProvider.JIRA,
        )
    )
    existing = result.scalar_one_or_none()
    meta = {
        "site_url": site,
        "email": body.email.strip(),
        "masked_token": masked,
        "last_project_key": projects[0]["key"] if projects else None,
    }
    if existing is None:
        db.add(
            EncryptedCredentials(
                user_id=current_user.user_id,
                provider=CredentialProvider.JIRA,
                encrypted_secret=encrypted,
                metadata_json=meta,
            )
        )
    else:
        existing.encrypted_secret = encrypted
        existing.metadata_json = meta

    await db.commit()
    return {"connected": True, "site_url": site, "projects": projects}


@router.get("/api/integrations/jira/projects")
async def get_cached_jira_projects(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    result = await db.execute(
        select(EncryptedCredentials).where(
            EncryptedCredentials.user_id == current_user.user_id,
            EncryptedCredentials.provider == CredentialProvider.JIRA,
        )
    )
    cred = result.scalar_one_or_none()
    if cred is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Jira Cloud is not connected."
        )

    meta = cred.metadata_json or {}
    token = CryptoVault().decrypt(cred.encrypted_secret, aad=f"{current_user.user_id}:jira")
    try:
        projects = await fetch_jira_projects(
            site_url=str(meta.get("site_url") or ""),
            email=str(meta.get("email") or ""),
            api_token=token,
        )
    except JiraClientError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc

    return {
        "site_url": meta.get("site_url"),
        "last_project_key": meta.get("last_project_key"),
        "projects": projects,
    }


@router.post("/api/projects/{project_id}/tasks/{version_number}/sync/jira")
async def sync_tasks_to_jira(
    version_number: int,
    body: JiraSyncRequest,
    project: Project = Depends(get_owned_project),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    batch_res = await db.execute(
        select(TaskBatchVersion).where(
            TaskBatchVersion.project_id == project.project_id,
            TaskBatchVersion.version_number == version_number,
        )
    )
    batch = batch_res.scalar_one_or_none()
    if batch is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Task batch not found")

    cred_res = await db.execute(
        select(EncryptedCredentials).where(
            EncryptedCredentials.user_id == current_user.user_id,
            EncryptedCredentials.provider == CredentialProvider.JIRA,
        )
    )
    cred = cred_res.scalar_one_or_none()
    if cred is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Jira Cloud is not connected. Connect your Jira account first.",
        )

    meta = dict(cred.metadata_json or {})
    token = CryptoVault().decrypt(cred.encrypted_secret, aad=f"{current_user.user_id}:jira")

    sync_result = await sync_task_batch_to_jira(
        site_url=str(meta.get("site_url") or ""),
        email=str(meta.get("email") or ""),
        api_token=token,
        jira_project_key=body.jira_project_key.strip(),
        tasks_payload=batch.tasks_json or {},
    )

    batch.jira_sync_metadata = sync_result
    meta["last_project_key"] = body.jira_project_key.strip()
    cred.metadata_json = meta
    await db.commit()
    return sync_result
