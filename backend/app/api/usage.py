"""BYOK token & USD spend aggregation endpoints and provider pricing registry."""

from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
from typing import Literal
from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth import get_current_user
from app.db.models import UsageLog, User
from app.db.session import get_db

router = APIRouter(prefix="/api/usage", tags=["usage"])

# Configurable per-1M-token pricing (USD) separating input vs output tokens
PROVIDER_PRICING_USD_PER_1M: dict[str, dict[str, Decimal]] = {
    "gemini": {"input": Decimal("1.25"), "output": Decimal("10.00")},
    "claude": {"input": Decimal("3.00"), "output": Decimal("15.00")},
    "gpt": {"input": Decimal("2.50"), "output": Decimal("10.00")},
}


def calculate_token_cost_usd(provider: str, input_tokens: int, output_tokens: int) -> Decimal:
    rates = PROVIDER_PRICING_USD_PER_1M.get(
        provider.lower(), {"input": Decimal("2.00"), "output": Decimal("8.00")}
    )
    in_cost = (Decimal(input_tokens) / Decimal(1_000_000)) * rates["input"]
    out_cost = (Decimal(output_tokens) / Decimal(1_000_000)) * rates["output"]
    return (in_cost + out_cost).quantize(Decimal("0.000001"))


class ProviderUsageSummary(BaseModel):
    provider: str
    prompts: int
    input_tokens: int
    output_tokens: int
    estimated_cost_usd: float


class UsageSummaryResponse(BaseModel):
    range: Literal["month", "all"]
    total_prompts: int
    total_input_tokens: int
    total_output_tokens: int
    total_cost_usd: float
    by_provider: dict[str, ProviderUsageSummary]


@router.get("", response_model=UsageSummaryResponse)
async def get_usage_summary(
    range: Literal["month", "all"] = Query(default="month"),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> UsageSummaryResponse:
    stmt = select(
        UsageLog.provider,
        func.count(UsageLog.log_id).label("prompts"),
        func.coalesce(func.sum(UsageLog.input_tokens), 0).label("in_tokens"),
        func.coalesce(func.sum(UsageLog.output_tokens), 0).label("out_tokens"),
        func.coalesce(func.sum(UsageLog.estimated_cost_usd), 0).label("cost_usd"),
    ).where(UsageLog.user_id == current_user.user_id)

    if range == "month":
        now = datetime.now(timezone.utc)
        month_start = datetime(now.year, now.month, 1, tzinfo=timezone.utc)
        stmt = stmt.where(UsageLog.created_at >= month_start)

    stmt = stmt.group_by(UsageLog.provider)
    rows = (await db.execute(stmt)).all()

    by_provider: dict[str, ProviderUsageSummary] = {
        p: ProviderUsageSummary(
            provider=p, prompts=0, input_tokens=0, output_tokens=0, estimated_cost_usd=0.0
        )
        for p in ("gemini", "claude", "gpt")
    }

    total_prompts = 0
    total_in = 0
    total_out = 0
    total_cost = 0.0

    for row in rows:
        prov = str(row.provider).lower()
        prompts = int(row.prompts or 0)
        in_tok = int(row.in_tokens or 0)
        out_tok = int(row.out_tokens or 0)
        cost = float(row.cost_usd or 0.0)

        by_provider[prov] = ProviderUsageSummary(
            provider=prov,
            prompts=prompts,
            input_tokens=in_tok,
            output_tokens=out_tok,
            estimated_cost_usd=round(cost, 4),
        )
        total_prompts += prompts
        total_in += in_tok
        total_out += out_tok
        total_cost += cost

    return UsageSummaryResponse(
        range=range,
        total_prompts=total_prompts,
        total_input_tokens=total_in,
        total_output_tokens=total_out,
        total_cost_usd=round(total_cost, 4),
        by_provider=by_provider,
    )
