"""Project CRUD endpoints with strict per-user ownership isolation."""

from __future__ import annotations

from datetime import datetime
from fastapi import APIRouter, Depends, HTTPException, Response, status
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth import get_current_user
from app.db.models import Project, User
from app.db.session import get_db
from app.services.sample_project import create_sample_project_for_user

router = APIRouter(prefix="/api/projects", tags=["projects"])


class ProjectCreateRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=200)

    @field_validator("name")
    @classmethod
    def _strip_name(cls, v: str) -> str:
        cleaned = v.strip()
        if not cleaned:
            raise ValueError("Project name cannot be blank")
        return cleaned


class ProjectRenameRequest(ProjectCreateRequest):
    pass


class ProjectResponse(BaseModel):
    project_id: str
    name: str
    created_at: datetime
    updated_at: datetime


def _to_response(p: Project) -> ProjectResponse:
    return ProjectResponse(
        project_id=p.project_id,
        name=p.name,
        created_at=p.created_at,
        updated_at=p.updated_at,
    )


async def get_owned_project(
    project_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Project:
    """Reusable authorization dependency guaranteeing strict project ownership."""
    result = await db.execute(
        select(Project).where(
            Project.project_id == project_id,
            Project.user_id == current_user.user_id,
        )
    )
    project = result.scalar_one_or_none()
    if project is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Project not found")
    return project


@router.get("", response_model=list[ProjectResponse])
async def list_projects(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[ProjectResponse]:
    result = await db.execute(
        select(Project)
        .where(Project.user_id == current_user.user_id)
        .order_by(desc(Project.updated_at))
    )
    return [_to_response(p) for p in result.scalars().all()]


@router.post("", response_model=ProjectResponse, status_code=status.HTTP_201_CREATED)
async def create_project(
    body: ProjectCreateRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> ProjectResponse:
    project = Project(user_id=current_user.user_id, name=body.name)
    db.add(project)
    await db.commit()
    await db.refresh(project)
    return _to_response(project)


@router.post("/sample", response_model=ProjectResponse, status_code=status.HTTP_201_CREATED)
async def create_sample_project(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> ProjectResponse:
    """Create a pre-populated 4-module sample project so visitors can explore Specflow with zero API key."""
    project = await create_sample_project_for_user(db, current_user.user_id)
    return _to_response(project)


@router.patch("/{project_id}", response_model=ProjectResponse)
async def rename_project(
    body: ProjectRenameRequest,
    project: Project = Depends(get_owned_project),
    db: AsyncSession = Depends(get_db),
) -> ProjectResponse:
    project.name = body.name
    await db.commit()
    await db.refresh(project)
    return _to_response(project)


@router.delete("/{project_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_project(
    project: Project = Depends(get_owned_project),
    db: AsyncSession = Depends(get_db),
) -> Response:
    await db.delete(project)
    await db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
