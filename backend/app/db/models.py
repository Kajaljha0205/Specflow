"""SQLAlchemy 2.0 ORM models for all 8 core PM Harness entities."""

from __future__ import annotations

import enum
import uuid
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    DateTime,
    Enum as SAEnum,
    ForeignKey,
    Index,
    Integer,
    JSON,
    Numeric,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.session import Base

# Native JSONB on PostgreSQL, transparent JSON fallback on SQLite for local offline tests
JSONBType = JSONB().with_variant(JSON(), "sqlite")


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _uuid_str() -> str:
    return str(uuid.uuid4())


class CredentialProvider(str, enum.Enum):
    GEMINI = "gemini"
    CLAUDE = "claude"
    GPT = "gpt"
    JIRA = "jira"


class User(Base):
    __tablename__ = "users"

    user_id: Mapped[str] = mapped_column(String(128), primary_key=True)  # Google Auth sub ID
    email: Mapped[str] = mapped_column(String(320), unique=True, nullable=False, index=True)
    display_name: Mapped[str] = mapped_column(String(200), nullable=False)
    theme_preference: Mapped[str] = mapped_column(String(16), nullable=False, default="light")
    granted_oauth_scopes: Mapped[list[str]] = mapped_column(JSONBType, nullable=False, default=list)
    encrypted_google_refresh_token: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow, onupdate=_utcnow
    )

    projects: Mapped[list[Project]] = relationship(back_populates="user", cascade="all, delete-orphan")
    credentials: Mapped[list[EncryptedCredentials]] = relationship(
        back_populates="user", cascade="all, delete-orphan"
    )
    usage_logs: Mapped[list[UsageLog]] = relationship(back_populates="user", cascade="all, delete-orphan")


class UsageLog(Base):
    __tablename__ = "usage_logs"
    __table_args__ = (
        Index("ix_usage_logs_user_created", "user_id", "created_at"),
    )

    log_id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    user_id: Mapped[str] = mapped_column(
        String(128), ForeignKey("users.user_id", ondelete="CASCADE"), nullable=False
    )
    project_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("projects.project_id", ondelete="SET NULL"), nullable=True
    )
    module: Mapped[str] = mapped_column(String(32), nullable=False)  # prd | mockup | tasks | slides
    provider: Mapped[str] = mapped_column(String(32), nullable=False)  # gemini | claude | gpt
    model_name: Mapped[str] = mapped_column(String(128), nullable=False)
    input_tokens: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    output_tokens: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    estimated_cost_usd: Mapped[Decimal] = mapped_column(
        Numeric(12, 6), nullable=False, default=Decimal("0.000000")
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow)

    user: Mapped[User] = relationship(back_populates="usage_logs")


class EncryptedCredentials(Base):
    __tablename__ = "encrypted_credentials"
    __table_args__ = (
        UniqueConstraint("user_id", "provider", name="uq_encrypted_credentials_user_provider"),
    )

    credential_id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    user_id: Mapped[str] = mapped_column(
        String(128), ForeignKey("users.user_id", ondelete="CASCADE"), nullable=False, index=True
    )
    provider: Mapped[CredentialProvider] = mapped_column(
        SAEnum(
            CredentialProvider,
            name="credential_provider_enum",
            values_callable=lambda e: [m.value for m in e],
        ),
        nullable=False,
    )
    encrypted_secret: Mapped[str] = mapped_column(Text, nullable=False)
    metadata_json: Mapped[dict[str, Any]] = mapped_column(
        "metadata", JSONBType, nullable=False, default=dict
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow, onupdate=_utcnow
    )

    user: Mapped[User] = relationship(back_populates="credentials")


class Project(Base):
    __tablename__ = "projects"
    __table_args__ = (
        Index("ix_projects_user_updated", "user_id", "updated_at"),
    )

    project_id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    user_id: Mapped[str] = mapped_column(
        String(128), ForeignKey("users.user_id", ondelete="CASCADE"), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow, onupdate=_utcnow
    )

    user: Mapped[User] = relationship(back_populates="projects")
    prd_versions: Mapped[list[PRDVersion]] = relationship(
        back_populates="project", cascade="all, delete-orphan"
    )
    mockup_versions: Mapped[list[MockupVersion]] = relationship(
        back_populates="project", cascade="all, delete-orphan"
    )
    task_batch_versions: Mapped[list[TaskBatchVersion]] = relationship(
        back_populates="project", cascade="all, delete-orphan"
    )
    presentation_versions: Mapped[list[PresentationVersion]] = relationship(
        back_populates="project", cascade="all, delete-orphan"
    )


class PRDVersion(Base):
    __tablename__ = "prd_versions"
    __table_args__ = (
        UniqueConstraint("project_id", "version_number", name="uq_prd_project_version"),
        Index("ix_prd_project_version", "project_id", "version_number"),
    )

    version_id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.project_id", ondelete="CASCADE"), nullable=False
    )
    version_number: Mapped[int] = mapped_column(Integer, nullable=False)
    chat_history: Mapped[list[dict[str, Any]]] = mapped_column(JSONBType, nullable=False, default=list)
    content_markdown: Mapped[str] = mapped_column(Text, nullable=False)
    model_used: Mapped[str] = mapped_column(String(128), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow)

    project: Mapped[Project] = relationship(back_populates="prd_versions")


class MockupVersion(Base):
    __tablename__ = "mockup_versions"
    __table_args__ = (
        UniqueConstraint("project_id", "version_number", name="uq_mockup_project_version"),
        Index("ix_mockup_project_version", "project_id", "version_number"),
    )

    mockup_id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.project_id", ondelete="CASCADE"), nullable=False
    )
    prd_version_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("prd_versions.version_id", ondelete="SET NULL"), nullable=True
    )
    uploaded_filename: Mapped[str | None] = mapped_column(String(255), nullable=True)
    version_number: Mapped[int] = mapped_column(Integer, nullable=False)
    chat_history: Mapped[list[dict[str, Any]]] = mapped_column(JSONBType, nullable=False, default=list)
    html_content: Mapped[str] = mapped_column(Text, nullable=False)
    screen_list_json: Mapped[list[dict[str, Any]]] = mapped_column(JSONBType, nullable=False, default=list)
    model_used: Mapped[str] = mapped_column(String(128), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow)

    project: Mapped[Project] = relationship(back_populates="mockup_versions")


class TaskBatchVersion(Base):
    __tablename__ = "task_batch_versions"
    __table_args__ = (
        UniqueConstraint("project_id", "version_number", name="uq_task_batch_project_version"),
        Index("ix_task_batch_project_version", "project_id", "version_number"),
    )

    batch_id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.project_id", ondelete="CASCADE"), nullable=False
    )
    prd_version_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("prd_versions.version_id", ondelete="SET NULL"), nullable=True
    )
    mockup_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("mockup_versions.mockup_id", ondelete="SET NULL"), nullable=True
    )
    uploaded_filename: Mapped[str | None] = mapped_column(String(255), nullable=True)
    version_number: Mapped[int] = mapped_column(Integer, nullable=False)
    chat_history: Mapped[list[dict[str, Any]]] = mapped_column(JSONBType, nullable=False, default=list)
    tasks_json: Mapped[dict[str, Any]] = mapped_column(JSONBType, nullable=False, default=dict)
    jira_sync_metadata: Mapped[dict[str, Any] | None] = mapped_column(JSONBType, nullable=True)
    model_used: Mapped[str] = mapped_column(String(128), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow)

    project: Mapped[Project] = relationship(back_populates="task_batch_versions")


class PresentationVersion(Base):
    __tablename__ = "presentation_versions"
    __table_args__ = (
        UniqueConstraint("project_id", "version_number", name="uq_presentation_project_version"),
        Index("ix_presentation_project_version", "project_id", "version_number"),
    )

    presentation_id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.project_id", ondelete="CASCADE"), nullable=False
    )
    prd_version_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("prd_versions.version_id", ondelete="SET NULL"), nullable=True
    )
    uploaded_filename: Mapped[str | None] = mapped_column(String(255), nullable=True)
    version_number: Mapped[int] = mapped_column(Integer, nullable=False)
    chat_history: Mapped[list[dict[str, Any]]] = mapped_column(JSONBType, nullable=False, default=list)
    slides_json: Mapped[list[dict[str, Any]]] = mapped_column(JSONBType, nullable=False, default=list)
    export_status: Mapped[dict[str, Any] | None] = mapped_column(JSONBType, nullable=True)
    model_used: Mapped[str] = mapped_column(String(128), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow)

    project: Mapped[Project] = relationship(back_populates="presentation_versions")
