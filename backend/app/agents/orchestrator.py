"""LangGraph deterministic 3-Agent orchestration loop (Orchestrator -> Worker -> Validation)."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any, Literal, Protocol, TypedDict

from langgraph.graph import END, StateGraph
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.llm_client import BYOKLLMClient, LLMResponse, PROVIDER_DISPLAY_LABELS
from app.api.usage import calculate_token_cost_usd
from app.db.models import UsageLog

MAX_RETRIES = 2

StageCallback = Callable[[str, dict[str, Any]], Awaitable[None]]


@dataclass(frozen=True)
class UsageRecord:
    provider: str
    model_name: str
    input_tokens: int
    output_tokens: int


@dataclass(frozen=True)
class ValidationOutcome:
    passed: bool
    errors: list[str] = field(default_factory=list)
    extra_usage: list[UsageRecord] = field(default_factory=list)


class ModuleStrategy(Protocol):
    module_name: str
    json_mode: bool

    def build_prompts(
        self,
        *,
        user_prompt: str,
        context: dict[str, Any],
        validation_errors: list[str],
    ) -> tuple[str, str]:
        """Return `(system_prompt, full_user_prompt)` including corrective feedback on retries."""
        ...

    async def validate(
        self,
        *,
        output: str,
        user_prompt: str,
        context: dict[str, Any],
        llm: BYOKLLMClient,
        provider: str,
        api_key: str,
    ) -> ValidationOutcome:
        """Audit Worker output and return pass/fail + structured corrective feedback."""
        ...


class AgentState(TypedDict, total=False):
    module: str
    user_prompt: str
    context: dict[str, Any]
    provider: str
    model_label: str
    retry_count: int
    worker_attempts: int
    system_prompt: str
    assembled_prompt: str
    output: str
    validation_passed: bool
    validation_errors: list[str]
    best_effort_warning: bool
    usage_records: list[UsageRecord]


@dataclass(frozen=True)
class PipelineResult:
    output: str
    provider: str
    model_label: str
    retries_used: int
    validation_passed: bool
    best_effort_warning: bool
    validation_errors: list[str]
    usage_records: list[UsageRecord]


async def run_three_agent_pipeline(
    *,
    strategy: ModuleStrategy,
    user_prompt: str,
    context: dict[str, Any],
    provider: str,
    api_key: str,
    llm: BYOKLLMClient | None = None,
    on_stage: StageCallback | None = None,
    max_retries: int = MAX_RETRIES,
) -> PipelineResult:
    """
    Execute Orchestrator -> Worker -> Validation in LangGraph with a hard retry cap (2 max).
    Every Worker and Validation LLM call is tracked in `usage_records`.
    """
    client = llm or BYOKLLMClient()
    model_label = PROVIDER_DISPLAY_LABELS.get(provider.lower(), provider)

    async def emit(event: str, data: dict[str, Any]) -> None:
        if on_stage is not None:
            await on_stage(event, data)

    async def orchestrator_node(state: AgentState) -> AgentState:
        retry_num = state.get("retry_count", 0)
        errors = state.get("validation_errors", [])
        await emit(
            "stage",
            {
                "stage": "orchestrator",
                "status": "active",
                "retry_count": retry_num,
                "max_retries": max_retries,
                "model_label": model_label,
                "message": (
                    f"Retrying with corrective feedback ({retry_num}/{max_retries})"
                    if retry_num > 0
                    else "Assembling project context"
                ),
            },
        )
        sys_prompt, usr_prompt = strategy.build_prompts(
            user_prompt=state["user_prompt"],
            context=state.get("context", {}),
            validation_errors=errors,
        )
        return {
            "system_prompt": sys_prompt,
            "assembled_prompt": usr_prompt,
        }

    async def worker_node(state: AgentState) -> AgentState:
        retry_num = state.get("retry_count", 0)
        await emit(
            "stage",
            {
                "stage": "worker",
                "status": "active",
                "retry_count": retry_num,
                "max_retries": max_retries,
                "model_label": model_label,
                "message": f"Generating via {model_label}",
            },
        )
        resp: LLMResponse = await client.complete(
            provider=provider,
            api_key=api_key,
            system_prompt=state["system_prompt"],
            user_prompt=state["assembled_prompt"],
            json_mode=strategy.json_mode,
        )
        records = list(state.get("usage_records", []))
        records.append(
            UsageRecord(
                provider=resp.provider,
                model_name=resp.model_name,
                input_tokens=resp.input_tokens,
                output_tokens=resp.output_tokens,
            )
        )
        return {
            "output": resp.content,
            "worker_attempts": state.get("worker_attempts", 0) + 1,
            "usage_records": records,
        }

    async def validation_node(state: AgentState) -> AgentState:
        retry_num = state.get("retry_count", 0)
        await emit(
            "stage",
            {
                "stage": "validation",
                "status": "active",
                "retry_count": retry_num,
                "max_retries": max_retries,
                "model_label": model_label,
                "message": "Checking schema & module rules",
            },
        )
        outcome = await strategy.validate(
            output=state.get("output", ""),
            user_prompt=state["user_prompt"],
            context=state.get("context", {}),
            llm=client,
            provider=provider,
            api_key=api_key,
        )
        records = list(state.get("usage_records", []))
        records.extend(outcome.extra_usage)

        if outcome.passed:
            await emit(
                "stage",
                {
                    "stage": "validation",
                    "status": "done",
                    "retry_count": retry_num,
                    "max_retries": max_retries,
                    "model_label": model_label,
                    "message": f"Passed • {retry_num}/{max_retries} retries",
                },
            )
            return {
                "validation_passed": True,
                "validation_errors": [],
                "best_effort_warning": False,
                "usage_records": records,
            }

        if retry_num < max_retries:
            next_retry = retry_num + 1
            await emit(
                "retry",
                {
                    "retry_count": next_retry,
                    "max_retries": max_retries,
                    "errors": outcome.errors,
                    "model_label": model_label,
                },
            )
            return {
                "validation_passed": False,
                "validation_errors": outcome.errors,
                "retry_count": next_retry,
                "best_effort_warning": False,
                "usage_records": records,
            }

        # Hard cap reached — return best-effort output with non-blocking warning
        await emit(
            "stage",
            {
                "stage": "validation",
                "status": "warning",
                "retry_count": retry_num,
                "max_retries": max_retries,
                "model_label": model_label,
                "errors": outcome.errors,
                "message": f"Best-effort output ({max_retries}/{max_retries} retries used)",
            },
        )
        return {
            "validation_passed": False,
            "validation_errors": outcome.errors,
            "best_effort_warning": True,
            "usage_records": records,
        }

    def route_after_validation(state: AgentState) -> Literal["orchestrator", "__end__"]:
        if state.get("validation_passed") or state.get("best_effort_warning"):
            return "__end__"
        return "orchestrator"

    graph = StateGraph(AgentState)
    graph.add_node("orchestrator", orchestrator_node)
    graph.add_node("worker", worker_node)
    graph.add_node("validation", validation_node)

    graph.set_entry_point("orchestrator")
    graph.add_edge("orchestrator", "worker")
    graph.add_edge("worker", "validation")
    graph.add_conditional_edges(
        "validation",
        route_after_validation,
        {"orchestrator": "orchestrator", "__end__": END},
    )

    compiled = graph.compile()
    final_state: AgentState = await compiled.ainvoke(
        {
            "module": strategy.module_name,
            "user_prompt": user_prompt,
            "context": context,
            "provider": provider,
            "model_label": model_label,
            "retry_count": 0,
            "worker_attempts": 0,
            "validation_passed": False,
            "validation_errors": [],
            "best_effort_warning": False,
            "usage_records": [],
        }
    )

    return PipelineResult(
        output=final_state.get("output", ""),
        provider=provider,
        model_label=model_label,
        retries_used=final_state.get("retry_count", 0),
        validation_passed=bool(final_state.get("validation_passed", False)),
        best_effort_warning=bool(final_state.get("best_effort_warning", False)),
        validation_errors=list(final_state.get("validation_errors", [])),
        usage_records=list(final_state.get("usage_records", [])),
    )


async def persist_usage_records(
    *,
    db: AsyncSession,
    user_id: str,
    project_id: str | None,
    module: str,
    records: list[UsageRecord],
) -> None:
    """Persist every LLM attempt (Worker + Validation, including retries) to UsageLog."""
    for rec in records:
        cost = calculate_token_cost_usd(rec.provider, rec.input_tokens, rec.output_tokens)
        db.add(
            UsageLog(
                user_id=user_id,
                project_id=project_id,
                module=module,
                provider=rec.provider,
                model_name=rec.model_name,
                input_tokens=rec.input_tokens,
                output_tokens=rec.output_tokens,
                estimated_cost_usd=cost,
            )
        )
    await db.flush()
