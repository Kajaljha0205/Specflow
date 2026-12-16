"""BYOK LLM & Jira encrypted credentials management (never returns raw keys)."""

from __future__ import annotations

from typing import Literal
from fastapi import APIRouter, Depends, HTTPException, Response, status
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth import get_current_user
from app.core.security import CryptoVault
from app.db.models import CredentialProvider, EncryptedCredentials, User
from app.db.session import get_db

router = APIRouter(prefix="/api/credentials", tags=["credentials"])

LLMProviderLiteral = Literal["gemini", "claude", "gpt"]
LLM_PROVIDERS: tuple[CredentialProvider, ...] = (
    CredentialProvider.GEMINI,
    CredentialProvider.CLAUDE,
    CredentialProvider.GPT,
)


class SaveLLMKeyRequest(BaseModel):
    api_key: str = Field(..., min_length=6, max_length=512)

    @field_validator("api_key")
    @classmethod
    def _strip_key(cls, v: str) -> str:
        cleaned = v.strip()
        if len(cleaned) < 6:
            raise ValueError("API key is too short")
        return cleaned


class LLMKeyStatus(BaseModel):
    provider: LLMProviderLiteral
    configured: bool
    masked_key: str | None = None


class JiraCredentialStatus(BaseModel):
    connected: bool
    site_url: str | None = None
    email: str | None = None
    masked_token: str | None = None
    last_project_key: str | None = None


class CredentialsSummaryResponse(BaseModel):
    llm: dict[str, LLMKeyStatus]
    jira: JiraCredentialStatus


@router.get("/llm", response_model=CredentialsSummaryResponse)
async def get_credentials_status(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> CredentialsSummaryResponse:
    result = await db.execute(
        select(EncryptedCredentials).where(EncryptedCredentials.user_id == current_user.user_id)
    )
    by_provider = {row.provider: row for row in result.scalars().all()}

    llm_map: dict[str, LLMKeyStatus] = {}
    for prov in LLM_PROVIDERS:
        row = by_provider.get(prov)
        llm_map[prov.value] = LLMKeyStatus(
            provider=prov.value,  # type: ignore[arg-type]
            configured=row is not None,
            masked_key=(row.metadata_json or {}).get("masked_key") if row else None,
        )

    jira_row = by_provider.get(CredentialProvider.JIRA)
    jira_meta = (jira_row.metadata_json or {}) if jira_row else {}
    jira_status = JiraCredentialStatus(
        connected=jira_row is not None,
        site_url=jira_meta.get("site_url"),
        email=jira_meta.get("email"),
        masked_token=jira_meta.get("masked_token"),
        last_project_key=jira_meta.get("last_project_key"),
    )

    return CredentialsSummaryResponse(llm=llm_map, jira=jira_status)


@router.put("/llm/{provider}", response_model=LLMKeyStatus)
async def upsert_llm_key(
    provider: LLMProviderLiteral,
    body: SaveLLMKeyRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> LLMKeyStatus:
    prov_enum = CredentialProvider(provider)
    vault = CryptoVault()
    ciphertext = vault.encrypt(body.api_key, aad=f"{current_user.user_id}:{provider}")
    masked = vault.mask_secret(body.api_key)

    result = await db.execute(
        select(EncryptedCredentials).where(
            EncryptedCredentials.user_id == current_user.user_id,
            EncryptedCredentials.provider == prov_enum,
        )
    )
    existing = result.scalar_one_or_none()
    if existing is None:
        db.add(
            EncryptedCredentials(
                user_id=current_user.user_id,
                provider=prov_enum,
                encrypted_secret=ciphertext,
                metadata_json={"masked_key": masked},
            )
        )
    else:
        existing.encrypted_secret = ciphertext
        existing.metadata_json = {"masked_key": masked}

    await db.commit()
    return LLMKeyStatus(provider=provider, configured=True, masked_key=masked)


@router.delete("/llm/{provider}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_llm_key(
    provider: LLMProviderLiteral,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Response:
    prov_enum = CredentialProvider(provider)
    result = await db.execute(
        select(EncryptedCredentials).where(
            EncryptedCredentials.user_id == current_user.user_id,
            EncryptedCredentials.provider == prov_enum,
        )
    )
    row = result.scalar_one_or_none()
    if row is not None:
        await db.delete(row)
        await db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.delete("/jira", status_code=status.HTTP_204_NO_CONTENT)
async def disconnect_jira_credentials(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Response:
    result = await db.execute(
        select(EncryptedCredentials).where(
            EncryptedCredentials.user_id == current_user.user_id,
            EncryptedCredentials.provider == CredentialProvider.JIRA,
        )
    )
    row = result.scalar_one_or_none()
    if row is not None:
        await db.delete(row)
        await db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
