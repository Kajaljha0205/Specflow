"""PRD Module API: immutable versioning, SSE 3-agent generation, reference upload & exports."""

from __future__ import annotations

import asyncio
import re
from datetime import datetime
from typing import Any, Literal

from fastapi import APIRouter, Depends, File, HTTPException, Query, Response, UploadFile, status
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import desc, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.guardrails import check_input_guardrail
from app.agents.llm_client import LLMClientError, resolve_user_api_key
from app.agents.orchestrator import persist_usage_records, run_three_agent_pipeline
from app.agents.prd_strategy import PRDStrategy
from app.agents.sse import acquire_project_generation_lock, format_sse
from app.api.projects import get_owned_project
from app.core.auth import INCREMENTAL_SCOPE_MAP, get_current_user
from app.db.models import PRDVersion, Project, User
from app.db.session import get_db
from app.services.document_extractor import extract_document_text
from app.services.prd_export import (
    export_prd_docx,
    export_prd_markdown,
    export_prd_pdf,
    export_prd_to_google_docs,
)

router = APIRouter(prefix="/api/projects/{project_id}/prds", tags=["prd"])


class PRDVersionResponse(BaseModel):
    version_id: str
    project_id: str
    version_number: int
    content_markdown: str
    model_used: str
    chat_history: list[dict[str, Any]]
    created_at: datetime


class GeneratePRDRequest(BaseModel):
    prompt: str = Field(..., min_length=2, max_length=12000)
    provider: Literal["gemini", "claude", "gpt"] = "gemini"
    template: Literal["standard", "lean", "prfaq", "ai_ml"] = "standard"
    parent_version: int | None = None
    reference_filename: str | None = None
    reference_text: str | None = None


class ReferenceUploadResponse(BaseModel):
    filename: str
    extension: str
    char_count: int
    truncated: bool
    extracted_text: str


def _to_response(v: PRDVersion) -> PRDVersionResponse:
    return PRDVersionResponse(
        version_id=v.version_id,
        project_id=v.project_id,
        version_number=v.version_number,
        content_markdown=v.content_markdown,
        model_used=v.model_used,
        chat_history=list(v.chat_history or []),
        created_at=v.created_at,
    )


def _slugify(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-") or "prd"


@router.get("", response_model=list[PRDVersionResponse])
async def list_prd_versions(
    project: Project = Depends(get_owned_project),
    db: AsyncSession = Depends(get_db),
) -> list[PRDVersionResponse]:
    result = await db.execute(
        select(PRDVersion)
        .where(PRDVersion.project_id == project.project_id)
        .order_by(desc(PRDVersion.version_number))
    )
    return [_to_response(v) for v in result.scalars().all()]


@router.get("/{version_number}", response_model=PRDVersionResponse)
async def get_prd_version(
    version_number: int,
    project: Project = Depends(get_owned_project),
    db: AsyncSession = Depends(get_db),
) -> PRDVersionResponse:
    result = await db.execute(
        select(PRDVersion).where(
            PRDVersion.project_id == project.project_id,
            PRDVersion.version_number == version_number,
        )
    )
    row = result.scalar_one_or_none()
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="PRD version not found")
    return _to_response(row)


@router.post("/upload-reference", response_model=ReferenceUploadResponse)
async def upload_prd_reference(
    file: UploadFile = File(...),
    _project: Project = Depends(get_owned_project),
) -> ReferenceUploadResponse:
    data = await file.read()
    extracted = extract_document_text(
        filename=file.filename or "reference.txt",
        data=data,
        content_type=file.content_type,
    )
    return ReferenceUploadResponse(
        filename=extracted.filename,
        extension=extracted.extension,
        char_count=extracted.char_count,
        truncated=extracted.truncated,
        extracted_text=extracted.text,
    )


@router.post("/generate")
async def generate_prd_stream(
    body: GeneratePRDRequest,
    project: Project = Depends(get_owned_project),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> StreamingResponse:
    """Run the 3-agent pipeline via SSE and persist a new immutable PRDVersion."""
    api_key = await resolve_user_api_key(
        db=db, user_id=current_user.user_id, provider=body.provider
    )
    guard = await check_input_guardrail(
        prompt=body.prompt, module="prd", provider=body.provider, api_key=api_key
    )
    if not guard.allowed and guard.reply:
        async def quick_reply():
            yield format_sse("chat_reply", {"message": guard.reply})
        return StreamingResponse(quick_reply(), media_type="text/event-stream")

    prior_row: PRDVersion | None = None
    if body.parent_version is not None:
        res = await db.execute(
            select(PRDVersion).where(
                PRDVersion.project_id == project.project_id,
                PRDVersion.version_number == body.parent_version,
            )
        )
        prior_row = res.scalar_one_or_none()
    else:
        res = await db.execute(
            select(PRDVersion)
            .where(PRDVersion.project_id == project.project_id)
            .order_by(desc(PRDVersion.version_number))
            .limit(1)
        )
        prior_row = res.scalar_one_or_none()

    async def event_stream():
        queue: asyncio.Queue[str | None] = asyncio.Queue()

        async def on_stage(event: str, data: dict[str, Any]) -> None:
            await queue.put(format_sse(event, data))

        async def run_job() -> None:
            try:
                async with acquire_project_generation_lock(project.project_id):
                    result = await run_three_agent_pipeline(
                        strategy=PRDStrategy(),
                        user_prompt=body.prompt,
                        context={
                            "project_name": project.name,
                            "template": body.template,
                            "prior_markdown": prior_row.content_markdown if prior_row else None,
                            "reference_text": body.reference_text,
                            "reference_filename": body.reference_filename,
                        },
                        provider=body.provider,
                        api_key=api_key,
                        on_stage=on_stage,
                    )

                    max_ver = (
                        await db.execute(
                            select(func.coalesce(func.max(PRDVersion.version_number), 0)).where(
                                PRDVersion.project_id == project.project_id
                            )
                        )
                    ).scalar_one()
                    next_ver = int(max_ver) + 1

                    history = list(prior_row.chat_history or []) if prior_row else []
                    history.append(
                        {
                            "role": "user",
                            "prompt": body.prompt,
                            "template": body.template,
                            "reference_filename": body.reference_filename,
                            "version": next_ver,
                            "model": result.model_label,
                            "validation_passed": result.validation_passed,
                            "validation_errors": result.validation_errors,
                        }
                    )

                    new_prd = PRDVersion(
                        project_id=project.project_id,
                        version_number=next_ver,
                        chat_history=history,
                        content_markdown=result.output,
                        model_used=result.model_label,
                    )
                    db.add(new_prd)
                    await persist_usage_records(
                        db=db,
                        user_id=current_user.user_id,
                        project_id=project.project_id,
                        module="prd",
                        records=result.usage_records,
                    )
                    await db.commit()
                    await db.refresh(new_prd)

                    await queue.put(
                        format_sse(
                            "complete",
                            {
                                "version": _to_response(new_prd).model_dump(mode="json"),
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
                await queue.put(format_sse("error", {"status": 500, "detail": f"PRD generation failed: {exc}"}))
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


@router.get("/{version_number}/export")
async def export_prd_local(
    version_number: int,
    format: Literal["md", "docx", "pdf"] = Query(default="md"),
    project: Project = Depends(get_owned_project),
    db: AsyncSession = Depends(get_db),
) -> Response:
    result = await db.execute(
        select(PRDVersion).where(
            PRDVersion.project_id == project.project_id,
            PRDVersion.version_number == version_number,
        )
    )
    prd = result.scalar_one_or_none()
    if prd is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="PRD version not found")

    slug = _slugify(project.name)
    if format == "md":
        payload = export_prd_markdown(
            project_name=project.name,
            version_number=prd.version_number,
            content_markdown=prd.content_markdown,
        )
        media_type = "text/markdown; charset=utf-8"
        filename = f"{slug}-prd-v{prd.version_number}.md"
    elif format == "docx":
        payload = export_prd_docx(
            project_name=project.name,
            version_number=prd.version_number,
            model_used=prd.model_used,
            content_markdown=prd.content_markdown,
        )
        media_type = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
        filename = f"{slug}-prd-v{prd.version_number}.docx"
    else:
        payload = export_prd_pdf(
            project_name=project.name,
            version_number=prd.version_number,
            model_used=prd.model_used,
            content_markdown=prd.content_markdown,
        )
        media_type = "application/pdf"
        filename = f"{slug}-prd-v{prd.version_number}.pdf"

    return Response(
        content=payload,
        media_type=media_type,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.post("/{version_number}/export/gdocs")
async def export_prd_gdocs(
    version_number: int,
    project: Project = Depends(get_owned_project),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> JSONResponse:
    result = await db.execute(
        select(PRDVersion).where(
            PRDVersion.project_id == project.project_id,
            PRDVersion.version_number == version_number,
        )
    )
    prd = result.scalar_one_or_none()
    if prd is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="PRD version not found")

    docs_scope = INCREMENTAL_SCOPE_MAP["docs"]
    if docs_scope not in (current_user.granted_oauth_scopes or []):
        return JSONResponse(
            status_code=status.HTTP_403_FORBIDDEN,
            content={
                "requires_oauth": True,
                "scope": docs_scope,
                "consent_url": "/api/auth/google/incremental?scope=docs&return_to=/workspace",
                "detail": "Google Docs write permission is required before exporting.",
            },
        )

    try:
        doc_url = await export_prd_to_google_docs(
            user=current_user,
            project_name=project.name,
            version_number=prd.version_number,
            content_markdown=prd.content_markdown,
        )
    except ValueError as exc:
        return JSONResponse(
            status_code=status.HTTP_403_FORBIDDEN,
            content={
                "requires_oauth": True,
                "scope": docs_scope,
                "consent_url": "/api/auth/google/incremental?scope=docs&return_to=/workspace",
                "detail": str(exc),
            },
        )

    return JSONResponse(status_code=200, content={"doc_url": doc_url})
