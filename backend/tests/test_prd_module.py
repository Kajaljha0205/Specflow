"""Tests for PRD Module: 7-section validation, SSE immutable versioning, reference upload & exports."""

from __future__ import annotations

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents import orchestrator as orch_mod
from app.agents.llm_client import BYOKLLMClient, LLMResponse
from app.agents.prd_strategy import PRDStrategy
from app.core.auth import sign_payload
from app.core.config import get_settings
from app.db.models import User

VALID_PRD_V1 = """## 1. Overview
Redesign the legacy 5-step checkout into a single-page experience for mobile and desktop shoppers.

## 2. Problem Statement
68% of mobile shoppers abandon checkout at the shipping-to-payment transition due to form fatigue.

## 3. Goals & Success Metrics
- Reduce mobile cart abandonment by 15% within 60 days.
- Cut median checkout completion time under 45 seconds.

## 4. User Personas & Flows
- Guest Mobile Shopper: Cart -> Email & Shipping -> Card Payment -> Order Confirmed.

## 5. Functional Requirements / User Stories
- US-1: Shoppers can complete checkout as a guest without creating an account.
- US-2: Inline validation runs on shipping address and card fields in real time.

## 6. Edge Cases & Non-Functional Requirements
- Graceful retry banner on 3DS timeout; LCP under 1.5 seconds on 4G mobile.

## 7. Risks & Assumptions
- Risk: Address autocomplete latency. Assumption: Existing Stripe gateway stays active.
"""

VALID_PRD_V2 = VALID_PRD_V1 + "\n- US-3: Shoppers can pay in 1 click using Apple Pay or UPI.\n"


class _MockLLM(BYOKLLMClient):
    def __init__(self, text: str) -> None:
        super().__init__()
        self._text = text

    async def complete(self, *, provider, api_key, system_prompt, user_prompt, **kwargs):
        return LLMResponse(
            content=self._text,
            provider=provider,
            model_name="gemini-2.5-pro",
            input_tokens=1200,
            output_tokens=800,
        )


async def test_prd_validator_catches_stubs_missing_sections_and_noop_revisions() -> None:
    strategy = PRDStrategy()
    llm = _MockLLM("")

    ok = await strategy.validate(
        output=VALID_PRD_V1, user_prompt="Draft", context={}, llm=llm, provider="gemini", api_key="k"
    )
    assert ok.passed is True

    bad_stub = await strategy.validate(
        output=VALID_PRD_V1.replace("Stripe", "TBD"),
        user_prompt="Draft",
        context={},
        llm=llm,
        provider="gemini",
        api_key="k",
    )
    assert bad_stub.passed is False
    assert any("TBD" in e for e in bad_stub.errors)

    noop_rev = await strategy.validate(
        output=VALID_PRD_V1,
        user_prompt="Add Apple Pay",
        context={"prior_markdown": VALID_PRD_V1},
        llm=llm,
        provider="gemini",
        api_key="k",
    )
    assert noop_rev.passed is False
    assert any("identical" in e for e in noop_rev.errors)

    # Nested ### subsections inside ## sections must count toward parent body
    nested = VALID_PRD_V1.replace(
        "## 2. Problem Statement\n68% of mobile shoppers",
        "## 2. Problem Statement\n### 2.1 Drop-off\n68% of mobile shoppers",
    )
    ok_nested = await strategy.validate(
        output=nested, user_prompt="Draft", context={}, llm=llm, provider="gemini", api_key="k"
    )
    assert ok_nested.passed is True

    # Explicit user-overridden section structure must pass validation
    custom_prd = (
        "## 1. Executive Summary\nComprehensive personal finance companion for salaried professionals.\n\n"
        "## 2. Target Audience\nSalaried professionals aged 24-40 seeking salary and tax clarity.\n\n"
        "## 3. Product Roadmap\nPhase 1 launches salary slip analyzer and expense tracking in Q1.\n"
    )
    ok_custom = await strategy.validate(
        output=custom_prd,
        user_prompt="Create a detailed PRD covering the following sections: 1. Executive Summary 2. Target Audience 3. Product Roadmap",
        context={},
        llm=llm,
        provider="gemini",
        api_key="k",
    )
    assert ok_custom.passed is True

    # Amazon PR/FAQ template validation
    prfaq_doc = (
        "## 1. Press Release\nToday Specflow launches instant AI product specifications for PM teams worldwide.\n\n"
        "## 2. Customer Problem & Solution\nPMs spend 12 hours a week writing specs and mockups manually across fragmented tools.\n\n"
        "## 3. Customer FAQs\nQ: Can I bring my own API keys? A: Yes, keys are encrypted with AES-256-GCM.\n\n"
        "## 4. Internal FAQs\nQ: What is the infrastructure cost? A: BYOK eliminates platform LLM COGS.\n"
    )
    ok_prfaq = await strategy.validate(
        output=prfaq_doc,
        user_prompt="Draft Specflow launch PR/FAQ",
        context={"template": "prfaq"},
        llm=llm,
        provider="gemini",
        api_key="k",
    )
    assert ok_prfaq.passed is True


async def test_prd_generation_immutable_versioning_upload_and_exports(
    async_session: AsyncSession,
    api_client: AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    user = User(
        user_id="u-prd-1",
        email="prd@example.com",
        display_name="PRD PM",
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

    # Save BYOK key & create project
    assert (
        await api_client.put(
            "/api/credentials/llm/gemini", json={"api_key": "AIzaSyTestPrdKey123456"}
        )
    ).status_code == 200
    proj_id = (await api_client.post("/api/projects", json={"name": "Checkout Flow"})).json()[
        "project_id"
    ]

    # Upload reference file
    up_resp = await api_client.post(
        f"/api/projects/{proj_id}/prds/upload-reference",
        files={"file": ("notes.md", b"# Interview Notes\nUsers want 1-click checkout.", "text/markdown")},
    )
    assert up_resp.status_code == 200
    assert "1-click checkout" in up_resp.json()["extracted_text"]

    # Generate PRD v1
    monkeypatch.setattr(orch_mod, "BYOKLLMClient", lambda: _MockLLM(VALID_PRD_V1))
    gen1 = await api_client.post(
        f"/api/projects/{proj_id}/prds/generate",
        json={"prompt": "Draft checkout PRD", "provider": "gemini"},
    )
    assert gen1.status_code == 200
    assert "event: complete" in gen1.text

    # Generate PRD v2
    monkeypatch.setattr(orch_mod, "BYOKLLMClient", lambda: _MockLLM(VALID_PRD_V2))
    gen2 = await api_client.post(
        f"/api/projects/{proj_id}/prds/generate",
        json={"prompt": "Add 1-click Apple Pay & UPI", "provider": "gemini", "parent_version": 1},
    )
    assert gen2.status_code == 200
    assert "event: complete" in gen2.text

    # Verify both immutable versions exist and v1 was NOT mutated
    versions = (await api_client.get(f"/api/projects/{proj_id}/prds")).json()
    assert [v["version_number"] for v in versions] == [2, 1]
    assert "Apple Pay" not in versions[1]["content_markdown"]
    assert "Apple Pay" in versions[0]["content_markdown"]

    # Local exports (.md, .docx, .pdf)
    md_resp = await api_client.get(f"/api/projects/{proj_id}/prds/2/export?format=md")
    assert md_resp.status_code == 200
    assert b"Apple Pay" in md_resp.content

    docx_resp = await api_client.get(f"/api/projects/{proj_id}/prds/2/export?format=docx")
    assert docx_resp.status_code == 200
    assert docx_resp.content[:2] == b"PK"  # valid zip/docx container

    pdf_resp = await api_client.get(f"/api/projects/{proj_id}/prds/2/export?format=pdf")
    assert pdf_resp.status_code == 200
    assert pdf_resp.content.startswith(b"%PDF")

    # Google Docs export without scope triggers incremental OAuth consent 403
    gdocs_resp = await api_client.post(f"/api/projects/{proj_id}/prds/2/export/gdocs")
    assert gdocs_resp.status_code == 403
    gdocs_body = gdocs_resp.json()
    assert gdocs_body["requires_oauth"] is True
    assert "scope=docs" in gdocs_body["consent_url"]
