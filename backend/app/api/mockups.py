"""Mockup Module API: multi-screen HTML generation, sandboxed CSP preview, HTML & PNG exports."""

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
from app.agents.mockup_strategy import MockupStrategy, extract_screen_list, strip_html_fences
from app.agents.orchestrator import persist_usage_records, run_three_agent_pipeline
from app.agents.sse import acquire_project_generation_lock, format_sse
from app.api.projects import get_owned_project
from app.core.auth import get_current_user
from app.db.models import MockupVersion, PRDVersion, Project, User
from app.db.session import get_db
from app.services.document_extractor import extract_document_text
from app.services.mockup_export import (
    PlaywrightExportUnavailableError,
    capture_mockup_pngs_isolated,
    inject_strict_csp,
)

router = APIRouter(prefix="/api/projects/{project_id}/mockups", tags=["mockup"])


class MockupVersionResponse(BaseModel):
    mockup_id: str
    project_id: str
    prd_version_id: str | None
    uploaded_filename: str | None
    version_number: int
    html_content: str
    sandboxed_html: str
    screen_list_json: list[dict[str, Any]]
    chat_history: list[dict[str, Any]]
    model_used: str
    created_at: datetime


class GenerateMockupRequest(BaseModel):
    prompt: str = Field(default="", max_length=12000)
    provider: Literal["gemini", "claude", "gpt"] = "gemini"
    prd_version_number: int | None = None
    uploaded_filename: str | None = None
    uploaded_prd_text: str | None = None
    parent_mockup_version: int | None = None


class UploadedPrdResponse(BaseModel):
    filename: str
    extension: str
    char_count: int
    extracted_text: str


def _to_response(m: MockupVersion) -> MockupVersionResponse:
    return MockupVersionResponse(
        mockup_id=m.mockup_id,
        project_id=m.project_id,
        prd_version_id=m.prd_version_id,
        uploaded_filename=m.uploaded_filename,
        version_number=m.version_number,
        html_content=m.html_content,
        sandboxed_html=inject_strict_csp(m.html_content),
        screen_list_json=list(m.screen_list_json or []),
        chat_history=list(m.chat_history or []),
        model_used=m.model_used,
        created_at=m.created_at,
    )


def _slugify(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-") or "mockup"


@router.get("", response_model=list[MockupVersionResponse])
async def list_mockup_versions(
    project: Project = Depends(get_owned_project),
    db: AsyncSession = Depends(get_db),
) -> list[MockupVersionResponse]:
    result = await db.execute(
        select(MockupVersion)
        .where(MockupVersion.project_id == project.project_id)
        .order_by(desc(MockupVersion.version_number))
    )
    return [_to_response(m) for m in result.scalars().all()]


@router.post("/upload-prd", response_model=UploadedPrdResponse)
async def upload_prd_for_mockup(
    file: UploadFile = File(...),
    _project: Project = Depends(get_owned_project),
) -> UploadedPrdResponse:
    data = await file.read()
    extracted = extract_document_text(
        filename=file.filename or "prd.md",
        data=data,
        content_type=file.content_type,
    )
    return UploadedPrdResponse(
        filename=extracted.filename,
        extension=extracted.extension,
        char_count=extracted.char_count,
        extracted_text=extracted.text,
    )


@router.post("/generate")
async def generate_mockup_stream(
    body: GenerateMockupRequest,
    project: Project = Depends(get_owned_project),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> StreamingResponse:
    """Run the 3-agent pipeline via SSE to generate or iterate a multi-screen HTML mockup."""
    api_key = await resolve_user_api_key(
        db=db, user_id=current_user.user_id, provider=body.provider
    )
    guard = await check_input_guardrail(
        prompt=body.prompt, module="mockup", provider=body.provider, api_key=api_key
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

    prior_mockup: MockupVersion | None = None
    if body.parent_mockup_version is not None:
        res = await db.execute(
            select(MockupVersion).where(
                MockupVersion.project_id == project.project_id,
                MockupVersion.version_number == body.parent_mockup_version,
            )
        )
        prior_mockup = res.scalar_one_or_none()

    if not prd_markdown and not prior_mockup and not body.prompt.strip():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Select a PRD version, upload a PRD file, or enter layout instructions to generate a mockup.",
        )

    async def event_stream():
        queue: asyncio.Queue[str | None] = asyncio.Queue()

        async def on_stage(event: str, data: dict[str, Any]) -> None:
            await queue.put(format_sse(event, data))

        async def run_job() -> None:
            try:
                async with acquire_project_generation_lock(project.project_id):
                    result = await run_three_agent_pipeline(
                        strategy=MockupStrategy(),
                        user_prompt=body.prompt,
                        context={
                            "project_name": project.name,
                            "prd_markdown": prd_markdown,
                            "prior_html": prior_mockup.html_content if prior_mockup else None,
                        },
                        provider=body.provider,
                        api_key=api_key,
                        on_stage=on_stage,
                    )

                    cleaned_html = strip_html_fences(result.output)
                    screens = extract_screen_list(cleaned_html)

                    max_ver = (
                        await db.execute(
                            select(func.coalesce(func.max(MockupVersion.version_number), 0)).where(
                                MockupVersion.project_id == project.project_id
                            )
                        )
                    ).scalar_one()
                    next_ver = int(max_ver) + 1

                    history = list(prior_mockup.chat_history or []) if prior_mockup else []
                    history.append(
                        {
                            "role": "user",
                            "prompt": body.prompt or "Initial multi-screen mockup generation",
                            "version": next_ver,
                            "model": result.model_label,
                            "validation_passed": result.validation_passed,
                            "validation_errors": result.validation_errors,
                        }
                    )

                    new_mockup = MockupVersion(
                        project_id=project.project_id,
                        prd_version_id=prd_row.version_id if prd_row else (prior_mockup.prd_version_id if prior_mockup else None),
                        uploaded_filename=body.uploaded_filename,
                        version_number=next_ver,
                        chat_history=history,
                        html_content=cleaned_html,
                        screen_list_json=screens,
                        model_used=result.model_label,
                    )
                    db.add(new_mockup)
                    await persist_usage_records(
                        db=db,
                        user_id=current_user.user_id,
                        project_id=project.project_id,
                        module="mockup",
                        records=result.usage_records,
                    )
                    await db.commit()
                    await db.refresh(new_mockup)

                    await queue.put(
                        format_sse(
                            "complete",
                            {
                                "version": _to_response(new_mockup).model_dump(mode="json"),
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
                await queue.put(format_sse("error", {"status": 500, "detail": f"Mockup generation failed: {exc}"}))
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


@router.get("/{version_number}/export/html")
async def export_mockup_html(
    version_number: int,
    project: Project = Depends(get_owned_project),
    db: AsyncSession = Depends(get_db),
) -> Response:
    result = await db.execute(
        select(MockupVersion).where(
            MockupVersion.project_id == project.project_id,
            MockupVersion.version_number == version_number,
        )
    )
    mockup = result.scalar_one_or_none()
    if mockup is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Mockup version not found")

    filename = f"{_slugify(project.name)}-mockup-v{mockup.version_number}.html"
    return Response(
        content=mockup.html_content.encode("utf-8"),
        media_type="text/html; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.post("/{version_number}/export/png")
async def export_mockup_png(
    version_number: int,
    project: Project = Depends(get_owned_project),
    db: AsyncSession = Depends(get_db),
) -> Response:
    result = await db.execute(
        select(MockupVersion).where(
            MockupVersion.project_id == project.project_id,
            MockupVersion.version_number == version_number,
        )
    )
    mockup = result.scalar_one_or_none()
    if mockup is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Mockup version not found")

    try:
        payload, media_type, filename = await capture_mockup_pngs_isolated(
            html_content=mockup.html_content,
            screen_list=list(mockup.screen_list_json or []),
            slug=_slugify(project.name),
            version_number=mockup.version_number,
        )
    except PlaywrightExportUnavailableError as exc:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)) from exc

    return Response(
        content=payload,
        media_type=media_type,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
