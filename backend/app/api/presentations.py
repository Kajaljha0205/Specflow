"""Presentation Module API: PRD-to-slides SSE generation, immutable versioning, .pptx & Google Slides."""

from __future__ import annotations

import asyncio
import re
from datetime import datetime
from typing import Any, Literal

from fastapi import APIRouter, Depends, File, HTTPException, Response, UploadFile, status
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import desc, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.guardrails import check_input_guardrail
from app.agents.llm_client import LLMClientError, resolve_user_api_key
from app.agents.orchestrator import persist_usage_records, run_three_agent_pipeline
from app.agents.slides_strategy import SlidesStrategy, parse_slides_json
from app.agents.sse import acquire_project_generation_lock, format_sse
from app.api.projects import get_owned_project
from app.core.auth import INCREMENTAL_SCOPE_MAP, get_current_user
from app.db.models import PRDVersion, PresentationVersion, Project, User
from app.db.session import get_db
from app.services.document_extractor import extract_document_text
from app.services.slides_export import export_slides_pptx, export_slides_to_google_slides

router = APIRouter(prefix="/api/projects/{project_id}/presentations", tags=["presentation"])


class PresentationVersionResponse(BaseModel):
    presentation_id: str
    project_id: str
    prd_version_id: str | None
    uploaded_filename: str | None
    version_number: int
    slides_json: list[dict[str, Any]]
    export_status: dict[str, Any] | None
    chat_history: list[dict[str, Any]]
    model_used: str
    created_at: datetime


class GeneratePresentationRequest(BaseModel):
    prompt: str = Field(default="", max_length=12000)
    provider: Literal["gemini", "claude", "gpt"] = "gemini"
    prd_version_number: int | None = None
    uploaded_filename: str | None = None
    uploaded_prd_text: str | None = None
    parent_deck_version: int | None = None


def _to_response(p: PresentationVersion) -> PresentationVersionResponse:
    return PresentationVersionResponse(
        presentation_id=p.presentation_id,
        project_id=p.project_id,
        prd_version_id=p.prd_version_id,
        uploaded_filename=p.uploaded_filename,
        version_number=p.version_number,
        slides_json=list(p.slides_json or []),
        export_status=p.export_status,
        chat_history=list(p.chat_history or []),
        model_used=p.model_used,
        created_at=p.created_at,
    )


def _slugify(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-") or "deck"


@router.get("", response_model=list[PresentationVersionResponse])
async def list_presentations(
    project: Project = Depends(get_owned_project),
    db: AsyncSession = Depends(get_db),
) -> list[PresentationVersionResponse]:
    result = await db.execute(
        select(PresentationVersion)
        .where(PresentationVersion.project_id == project.project_id)
        .order_by(desc(PresentationVersion.version_number))
    )
    return [_to_response(p) for p in result.scalars().all()]


@router.post("/upload-prd")
async def upload_prd_for_slides(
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


@router.post("/generate")
async def generate_presentation_stream(
    body: GeneratePresentationRequest,
    project: Project = Depends(get_owned_project),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> StreamingResponse:
    api_key = await resolve_user_api_key(
        db=db, user_id=current_user.user_id, provider=body.provider
    )
    guard = await check_input_guardrail(
        prompt=body.prompt, module="slides", provider=body.provider, api_key=api_key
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

    prior_deck: PresentationVersion | None = None
    if body.parent_deck_version is not None:
        res = await db.execute(
            select(PresentationVersion).where(
                PresentationVersion.project_id == project.project_id,
                PresentationVersion.version_number == body.parent_deck_version,
            )
        )
        prior_deck = res.scalar_one_or_none()

    if not prd_markdown and not prior_deck and not body.prompt.strip():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Select a PRD version, upload a PRD file, or enter executive framing notes first.",
        )

    async def event_stream():
        queue: asyncio.Queue[str | None] = asyncio.Queue()

        async def on_stage(event: str, data: dict[str, Any]) -> None:
            await queue.put(format_sse(event, data))

        async def run_job() -> None:
            try:
                async with acquire_project_generation_lock(project.project_id):
                    result = await run_three_agent_pipeline(
                        strategy=SlidesStrategy(),
                        user_prompt=body.prompt,
                        context={
                            "project_name": project.name,
                            "prd_markdown": prd_markdown,
                            "prior_slides": list(prior_deck.slides_json or []) if prior_deck else None,
                        },
                        provider=body.provider,
                        api_key=api_key,
                        on_stage=on_stage,
                    )

                    slides = parse_slides_json(result.output) or []

                    max_ver = (
                        await db.execute(
                            select(func.coalesce(func.max(PresentationVersion.version_number), 0)).where(
                                PresentationVersion.project_id == project.project_id
                            )
                        )
                    ).scalar_one()
                    next_ver = int(max_ver) + 1

                    history = list(prior_deck.chat_history or []) if prior_deck else []
                    history.append(
                        {
                            "role": "user",
                            "prompt": body.prompt or "Initial executive deck generation",
                            "version": next_ver,
                            "model": result.model_label,
                            "validation_passed": result.validation_passed,
                            "validation_errors": result.validation_errors,
                        }
                    )

                    new_deck = PresentationVersion(
                        project_id=project.project_id,
                        prd_version_id=prd_row.version_id if prd_row else (prior_deck.prd_version_id if prior_deck else None),
                        uploaded_filename=body.uploaded_filename,
                        version_number=next_ver,
                        chat_history=history,
                        slides_json=slides,
                        export_status=None,
                        model_used=result.model_label,
                    )
                    db.add(new_deck)
                    await persist_usage_records(
                        db=db,
                        user_id=current_user.user_id,
                        project_id=project.project_id,
                        module="slides",
                        records=result.usage_records,
                    )
                    await db.commit()
                    await db.refresh(new_deck)

                    await queue.put(
                        format_sse(
                            "complete",
                            {
                                "version": _to_response(new_deck).model_dump(mode="json"),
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
                await queue.put(format_sse("error", {"status": 500, "detail": f"Presentation generation failed: {exc}"}))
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


@router.get("/{version_number}/export/pptx")
async def export_presentation_pptx(
    version_number: int,
    project: Project = Depends(get_owned_project),
    db: AsyncSession = Depends(get_db),
) -> Response:
    result = await db.execute(
        select(PresentationVersion).where(
            PresentationVersion.project_id == project.project_id,
            PresentationVersion.version_number == version_number,
        )
    )
    deck = result.scalar_one_or_none()
    if deck is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Presentation not found")

    pptx_bytes = export_slides_pptx(
        project_name=project.name,
        slides=list(deck.slides_json or []),
    )
    filename = f"{_slugify(project.name)}-deck-v{deck.version_number}.pptx"
    return Response(
        content=pptx_bytes,
        media_type="application/vnd.openxmlformats-officedocument.presentationml.presentation",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.post("/{version_number}/export/gslides")
async def export_presentation_gslides(
    version_number: int,
    project: Project = Depends(get_owned_project),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> JSONResponse:
    result = await db.execute(
        select(PresentationVersion).where(
            PresentationVersion.project_id == project.project_id,
            PresentationVersion.version_number == version_number,
        )
    )
    deck = result.scalar_one_or_none()
    if deck is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Presentation not found")

    slides_scope = INCREMENTAL_SCOPE_MAP["slides"]
    if slides_scope not in (current_user.granted_oauth_scopes or []):
        return JSONResponse(
            status_code=status.HTTP_403_FORBIDDEN,
            content={
                "requires_oauth": True,
                "scope": slides_scope,
                "consent_url": "/api/auth/google/incremental?scope=slides&return_to=/workspace",
                "detail": "Google Slides write permission is required before uploading.",
            },
        )

    try:
        slides_url = await export_slides_to_google_slides(
            user=current_user,
            project_name=project.name,
            version_number=deck.version_number,
            slides=list(deck.slides_json or []),
        )
    except ValueError as exc:
        return JSONResponse(
            status_code=status.HTTP_403_FORBIDDEN,
            content={
                "requires_oauth": True,
                "scope": slides_scope,
                "consent_url": "/api/auth/google/incremental?scope=slides&return_to=/workspace",
                "detail": str(exc),
            },
        )

    deck.export_status = {"google_slides_url": slides_url}
    await db.commit()
    return JSONResponse(status_code=200, content={"slides_url": slides_url})
