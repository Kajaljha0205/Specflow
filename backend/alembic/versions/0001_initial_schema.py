"""Initial schema for all 8 core PM Harness entities.

Revision ID: 0001_initial_schema
Revises:
Create Date: 2026-12-14
"""

from __future__ import annotations

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "0001_initial_schema"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

JSONB_VARIANT = postgresql.JSONB(astext_type=sa.Text()).with_variant(sa.JSON(), "sqlite")
PROVIDER_ENUM = sa.Enum("gemini", "claude", "gpt", "jira", name="credential_provider_enum")


def upgrade() -> None:
    op.create_table(
        "users",
        sa.Column("user_id", sa.String(length=128), primary_key=True),
        sa.Column("email", sa.String(length=320), nullable=False, unique=True),
        sa.Column("display_name", sa.String(length=200), nullable=False),
        sa.Column("theme_preference", sa.String(length=16), nullable=False, server_default="light"),
        sa.Column("granted_oauth_scopes", JSONB_VARIANT, nullable=False),
        sa.Column("encrypted_google_refresh_token", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_users_email", "users", ["email"], unique=True)

    op.create_table(
        "projects",
        sa.Column("project_id", sa.String(length=36), primary_key=True),
        sa.Column(
            "user_id",
            sa.String(length=128),
            sa.ForeignKey("users.user_id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_projects_user_id", "projects", ["user_id"])
    op.create_index("ix_projects_user_updated", "projects", ["user_id", "updated_at"])

    op.create_table(
        "encrypted_credentials",
        sa.Column("credential_id", sa.String(length=36), primary_key=True),
        sa.Column(
            "user_id",
            sa.String(length=128),
            sa.ForeignKey("users.user_id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("provider", PROVIDER_ENUM, nullable=False),
        sa.Column("encrypted_secret", sa.Text(), nullable=False),
        sa.Column("metadata", JSONB_VARIANT, nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("user_id", "provider", name="uq_encrypted_credentials_user_provider"),
    )
    op.create_index("ix_encrypted_credentials_user_id", "encrypted_credentials", ["user_id"])

    op.create_table(
        "usage_logs",
        sa.Column("log_id", sa.String(length=36), primary_key=True),
        sa.Column(
            "user_id",
            sa.String(length=128),
            sa.ForeignKey("users.user_id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "project_id",
            sa.String(length=36),
            sa.ForeignKey("projects.project_id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("module", sa.String(length=32), nullable=False),
        sa.Column("provider", sa.String(length=32), nullable=False),
        sa.Column("model_name", sa.String(length=128), nullable=False),
        sa.Column("input_tokens", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("output_tokens", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("estimated_cost_usd", sa.Numeric(12, 6), nullable=False, server_default="0"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_usage_logs_user_created", "usage_logs", ["user_id", "created_at"])

    op.create_table(
        "prd_versions",
        sa.Column("version_id", sa.String(length=36), primary_key=True),
        sa.Column(
            "project_id",
            sa.String(length=36),
            sa.ForeignKey("projects.project_id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("version_number", sa.Integer(), nullable=False),
        sa.Column("chat_history", JSONB_VARIANT, nullable=False),
        sa.Column("content_markdown", sa.Text(), nullable=False),
        sa.Column("model_used", sa.String(length=128), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("project_id", "version_number", name="uq_prd_project_version"),
    )
    op.create_index("ix_prd_project_version", "prd_versions", ["project_id", "version_number"])

    op.create_table(
        "mockup_versions",
        sa.Column("mockup_id", sa.String(length=36), primary_key=True),
        sa.Column(
            "project_id",
            sa.String(length=36),
            sa.ForeignKey("projects.project_id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "prd_version_id",
            sa.String(length=36),
            sa.ForeignKey("prd_versions.version_id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("uploaded_filename", sa.String(length=255), nullable=True),
        sa.Column("version_number", sa.Integer(), nullable=False),
        sa.Column("chat_history", JSONB_VARIANT, nullable=False),
        sa.Column("html_content", sa.Text(), nullable=False),
        sa.Column("screen_list_json", JSONB_VARIANT, nullable=False),
        sa.Column("model_used", sa.String(length=128), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("project_id", "version_number", name="uq_mockup_project_version"),
    )
    op.create_index("ix_mockup_project_version", "mockup_versions", ["project_id", "version_number"])

    op.create_table(
        "task_batch_versions",
        sa.Column("batch_id", sa.String(length=36), primary_key=True),
        sa.Column(
            "project_id",
            sa.String(length=36),
            sa.ForeignKey("projects.project_id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "prd_version_id",
            sa.String(length=36),
            sa.ForeignKey("prd_versions.version_id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "mockup_id",
            sa.String(length=36),
            sa.ForeignKey("mockup_versions.mockup_id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("uploaded_filename", sa.String(length=255), nullable=True),
        sa.Column("version_number", sa.Integer(), nullable=False),
        sa.Column("chat_history", JSONB_VARIANT, nullable=False),
        sa.Column("tasks_json", JSONB_VARIANT, nullable=False),
        sa.Column("jira_sync_metadata", JSONB_VARIANT, nullable=True),
        sa.Column("model_used", sa.String(length=128), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("project_id", "version_number", name="uq_task_batch_project_version"),
    )
    op.create_index(
        "ix_task_batch_project_version", "task_batch_versions", ["project_id", "version_number"]
    )

    op.create_table(
        "presentation_versions",
        sa.Column("presentation_id", sa.String(length=36), primary_key=True),
        sa.Column(
            "project_id",
            sa.String(length=36),
            sa.ForeignKey("projects.project_id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "prd_version_id",
            sa.String(length=36),
            sa.ForeignKey("prd_versions.version_id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("uploaded_filename", sa.String(length=255), nullable=True),
        sa.Column("version_number", sa.Integer(), nullable=False),
        sa.Column("chat_history", JSONB_VARIANT, nullable=False),
        sa.Column("slides_json", JSONB_VARIANT, nullable=False),
        sa.Column("export_status", JSONB_VARIANT, nullable=True),
        sa.Column("model_used", sa.String(length=128), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("project_id", "version_number", name="uq_presentation_project_version"),
    )
    op.create_index(
        "ix_presentation_project_version",
        "presentation_versions",
        ["project_id", "version_number"],
    )


def downgrade() -> None:
    op.drop_table("presentation_versions")
    op.drop_table("task_batch_versions")
    op.drop_table("mockup_versions")
    op.drop_table("prd_versions")
    op.drop_table("usage_logs")
    op.drop_table("encrypted_credentials")
    op.drop_table("projects")
    op.drop_table("users")
    if op.get_bind().dialect.name == "postgresql":
        PROVIDER_ENUM.drop(op.get_bind(), checkfirst=True)
