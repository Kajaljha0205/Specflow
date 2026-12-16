"""Tests for Presentation Module: scannability validation, SSE deck versioning, .pptx & Google Slides."""

from __future__ import annotations

import io
import json
import pytest
from httpx import AsyncClient
from pptx import Presentation
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents import orchestrator as orch_mod
from app.agents.llm_client import BYOKLLMClient, LLMResponse
from app.agents.slides_strategy import SlidesStrategy
from app.core.auth import sign_payload
from app.core.config import get_settings
from app.db.models import User

VALID_DECK = {
    "slides": [
        {
            "type": "title",
            "tag": "EXECUTIVE BRIEF • Q1",
            "title": "FinWise AI",
            "subtitle": "Personal finance companion for salaried professionals",
            "metrics": [
                {"label": "Target MAU", "value": "50k"},
                {"label": "Activation Lift", "value": "+32%"},
                {"label": "Launch", "value": "8 Weeks"},
            ],
        },
        {
            "type": "problem",
            "tag": "01 • PROBLEM",
            "title": "Why Salaried Users Struggle Today",
            "bullets": [
                "Complex salary slips obscure net tax and benefit deductions.",
                "Existing trackers log expenses without actionable guidance.",
                "Lack of automated goal planning causes missed savings targets.",
            ],
            "callout": {"value": "74%", "label": "Don't understand tax components"},
        },
        {
            "type": "solution",
            "tag": "02 • SOLUTION",
            "title": "AI-Guided Financial Companion",
            "cards": [
                {"title": "Salary Slip Analyzer", "desc": "Instant breakdown of gross, deductions, and tax savings."},
                {"title": "Smart Budget Planner", "desc": "Automated monthly budgets tied to real income."},
                {"title": "AI Finance Assistant", "desc": "Conversational Q&A grounded in user finances."},
            ],
        },
        {
            "type": "roadmap",
            "tag": "03 • ROADMAP",
            "title": "8-Week Phased Launch",
            "phases": [
                {"phase": "Weeks 1–3", "title": "Core Ingestion", "desc": "Salary slip OCR and expense categorization."},
                {"phase": "Weeks 4–6", "title": "AI Assistant", "desc": "Budgeting, savings goals, and grounded Q&A."},
                {"phase": "Weeks 7–8", "title": "Beta Rollout", "desc": "Security audit and staged user rollout."},
            ],
        },
        {
            "type": "risks",
            "tag": "04 • RISKS & ASK",
            "title": "Mitigations & Leadership Decision",
            "risks": [
                {"risk": "PII sensitivity in salary slips", "mitigation": "AES-256-GCM encryption and zero training retention."},
                {"risk": "Hallucinated tax advice", "mitigation": "Deterministic tax rule engine with disclaimers."},
            ],
            "ask": "Leadership Ask: Approve 2 FE + 2 BE engineers for Sprint 1 kickoff.",
        },
    ]
}


class _MockSlidesLLM(BYOKLLMClient):
    async def complete(self, *, provider, api_key, system_prompt, user_prompt, **kwargs):
        return LLMResponse(
            content=json.dumps(VALID_DECK),
            provider=provider,
            model_name="gemini-3.5-flash",
            input_tokens=1500,
            output_tokens=1200,
        )


async def test_slides_validator_checks_scannability_and_narrative() -> None:
    strategy = SlidesStrategy()
    llm = _MockSlidesLLM()

    ok = await strategy.validate(
        output=json.dumps(VALID_DECK),
        user_prompt="",
        context={},
        llm=llm,
        provider="gemini",
        api_key="k",
    )
    assert ok.passed is True

    wall_of_text = json.loads(json.dumps(VALID_DECK))
    wall_of_text["slides"][1]["bullets"] = ["word " * 45]
    bad = await strategy.validate(
        output=json.dumps(wall_of_text),
        user_prompt="",
        context={},
        llm=llm,
        provider="gemini",
        api_key="k",
    )
    assert bad.passed is False
    assert any("wall-of-text" in e for e in bad.errors)


async def test_presentation_sse_pptx_export_and_gslides_incremental_oauth(
    async_session: AsyncSession,
    api_client: AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    user = User(
        user_id="u-slides-1",
        email="slides@example.com",
        display_name="Slides PM",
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

    await api_client.put("/api/credentials/llm/gemini", json={"api_key": "AQ.ASlidesKey1234"})
    proj_id = (await api_client.post("/api/projects", json={"name": "FinWise AI"})).json()[
        "project_id"
    ]

    monkeypatch.setattr(orch_mod, "BYOKLLMClient", lambda: _MockSlidesLLM())
    gen = await api_client.post(
        f"/api/projects/{proj_id}/presentations/generate",
        json={"prompt": "Build executive leadership deck", "provider": "gemini"},
    )
    assert gen.status_code == 200
    assert "event: complete" in gen.text

    decks = (await api_client.get(f"/api/projects/{proj_id}/presentations")).json()
    assert len(decks) == 1
    assert len(decks[0]["slides_json"]) == 5

    # Editable PowerPoint (.pptx) export opens cleanly in python-pptx with 5 slides
    pptx_resp = await api_client.get(f"/api/projects/{proj_id}/presentations/1/export/pptx")
    assert pptx_resp.status_code == 200
    prs = Presentation(io.BytesIO(pptx_resp.content))
    assert len(prs.slides) == 5

    # Google Slides export without scope triggers incremental OAuth consent 403
    gs_resp = await api_client.post(f"/api/projects/{proj_id}/presentations/1/export/gslides")
    assert gs_resp.status_code == 403
    gs_body = gs_resp.json()
    assert gs_body["requires_oauth"] is True
    assert "scope=slides" in gs_body["consent_url"]
