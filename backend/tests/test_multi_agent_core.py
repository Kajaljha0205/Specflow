"""Unit tests for LangGraph 3-Agent loop, hard 2-retry cap, UsageLog accounting & SSE lock."""

from __future__ import annotations

import asyncio
import pytest
from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.llm_client import BYOKLLMClient, LLMResponse
from app.agents.orchestrator import (
    ValidationOutcome,
    persist_usage_records,
    run_three_agent_pipeline,
)
from app.agents.sse import acquire_project_generation_lock, format_sse
from app.db.models import Project, UsageLog, User


class _StubLLMClient(BYOKLLMClient):
    def __init__(self, responses: list[str]) -> None:
        super().__init__()
        self._responses = list(responses)
        self.received_prompts: list[str] = []

    async def complete(
        self,
        *,
        provider: str,
        api_key: str,
        system_prompt: str,
        user_prompt: str,
        model_name: str | None = None,
        json_mode: bool = False,
        temperature: float = 0.2,
    ) -> LLMResponse:
        self.received_prompts.append(user_prompt)
        idx = min(len(self.received_prompts) - 1, len(self._responses) - 1)
        return LLMResponse(
            content=self._responses[idx],
            provider=provider,
            model_name=model_name or "gemini-2.5-pro",
            input_tokens=1000,
            output_tokens=500,
        )


class _StubStrategy:
    module_name = "prd"
    json_mode = False

    def build_prompts(self, *, user_prompt: str, context: dict, validation_errors: list[str]):
        if validation_errors:
            feedback = "\n".join(f"- {e}" for e in validation_errors)
            return ("System", f"{user_prompt}\nFIX:\n{feedback}")
        return ("System", user_prompt)

    async def validate(self, *, output: str, user_prompt: str, context: dict, llm, provider: str, api_key: str):
        if "TBD" in output:
            return ValidationOutcome(passed=False, errors=["Contains placeholder stub 'TBD'"])
        return ValidationOutcome(passed=True)


async def test_pipeline_zero_retry_pass_and_usage_logging(async_session: AsyncSession) -> None:
    user = User(user_id="u-ag-1", email="ag1@example.com", display_name="Agent Tester")
    proj = Project(user_id=user.user_id, name="Test Proj")
    async_session.add_all([user, proj])
    await async_session.commit()

    events: list[tuple[str, dict]] = []

    async def on_stage(event: str, data: dict) -> None:
        events.append((event, data))

    llm = _StubLLMClient(["# Complete PRD without stubs"])
    result = await run_three_agent_pipeline(
        strategy=_StubStrategy(),
        user_prompt="Draft checkout PRD",
        context={},
        provider="gemini",
        api_key="AIzaSyFakeTestKey12345678",
        llm=llm,
        on_stage=on_stage,
    )

    assert result.validation_passed is True
    assert result.best_effort_warning is False
    assert result.retries_used == 0
    assert len(result.usage_records) == 1
    assert [e[1].get("stage") for e in events if e[0] == "stage"] == [
        "orchestrator",
        "worker",
        "validation",
        "validation",
    ]

    await persist_usage_records(
        db=async_session,
        user_id=user.user_id,
        project_id=proj.project_id,
        module="prd",
        records=result.usage_records,
    )
    await async_session.commit()

    logs = (
        await async_session.execute(select(UsageLog).where(UsageLog.user_id == user.user_id))
    ).scalars().all()
    assert len(logs) == 1
    assert logs[0].input_tokens == 1000
    assert logs[0].output_tokens == 500
    assert logs[0].estimated_cost_usd > 0


async def test_pipeline_recovers_on_retry_1_with_corrective_feedback() -> None:
    llm = _StubLLMClient(["Draft with TBD placeholder", "Clean final PRD"])
    result = await run_three_agent_pipeline(
        strategy=_StubStrategy(),
        user_prompt="Draft checkout PRD",
        context={},
        provider="claude",
        api_key="sk-ant-fake-test-key-1234",
        llm=llm,
    )

    assert result.validation_passed is True
    assert result.best_effort_warning is False
    assert result.retries_used == 1
    assert len(result.usage_records) == 2
    assert "Contains placeholder stub 'TBD'" in llm.received_prompts[1]


async def test_pipeline_enforces_hard_2_retry_cap_and_returns_best_effort_warning(
    async_session: AsyncSession,
) -> None:
    user = User(user_id="u-ag-cap", email="cap@example.com", display_name="Cap Tester")
    async_session.add(user)
    await async_session.commit()

    # Always fails validation -> must stop after 2 retries (3 total worker attempts)
    llm = _StubLLMClient(["Attempt 1 TBD", "Attempt 2 TBD", "Attempt 3 TBD", "Attempt 4 SHOULD NOT RUN"])
    result = await run_three_agent_pipeline(
        strategy=_StubStrategy(),
        user_prompt="Draft checkout PRD",
        context={},
        provider="gpt",
        api_key="sk-proj-fake-test-key-1234",
        llm=llm,
    )

    assert result.validation_passed is False
    assert result.best_effort_warning is True
    assert result.retries_used == 2
    assert len(llm.received_prompts) == 3
    assert result.output == "Attempt 3 TBD"
    assert "Contains placeholder stub 'TBD'" in result.validation_errors
    assert len(result.usage_records) == 3

    # All 3 attempts must be recorded in UsageLog
    await persist_usage_records(
        db=async_session,
        user_id=user.user_id,
        project_id=None,
        module="prd",
        records=result.usage_records,
    )
    await async_session.commit()
    logs = (
        await async_session.execute(select(UsageLog).where(UsageLog.user_id == user.user_id))
    ).scalars().all()
    assert len(logs) == 3


async def test_sse_format_and_per_project_concurrency_lock() -> None:
    chunk = format_sse("stage", {"stage": "worker", "retry_count": 0})
    assert chunk.startswith("event: stage\ndata: ")
    assert chunk.endswith("\n\n")

    async with acquire_project_generation_lock("proj-lock-1"):
        with pytest.raises(HTTPException) as exc:
            async with acquire_project_generation_lock("proj-lock-1"):
                await asyncio.sleep(0)
        assert exc.value.status_code == 409
