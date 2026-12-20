"""LLM usage accounting and monthly budgets (D-10 (4)).

Every provider call writes one ``llm_usage`` row, successful or not. Cost uses the
owner-entered price of the model; without a price the call counts tokens only and
the UI shows "budget not enforced" for that model. The month is the calendar month
in the owner's timezone. 80% warns, 100% blocks with ``budget_exceeded``.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.clock import now_iso, to_iso, utcnow
from app.core.errors import ApiError
from app.db.models import LlmUsage, Provider
from app.services.settings import get_user, get_value

WARN_RATIO = 0.8
GLOBAL_BUDGET_KEY = "llm.monthly_budget_usd"


def model_price(provider: Provider, model: str) -> dict[str, float] | None:
    if not provider.pricing_json:
        return None
    prices = json.loads(provider.pricing_json)
    price = prices.get(model) if isinstance(prices, dict) else None
    if not isinstance(price, dict):
        return None
    try:
        return {"in": float(price["in_per_mtok"]), "out": float(price["out_per_mtok"])}
    except (KeyError, TypeError, ValueError):
        return None


def cost_usd(provider: Provider, model: str, tokens_in: int, tokens_out: int) -> float | None:
    price = model_price(provider, model)
    if price is None:
        return None
    return round((tokens_in * price["in"] + tokens_out * price["out"]) / 1_000_000, 6)


async def record(
    session: AsyncSession,
    provider: Provider,
    *,
    model: str,
    role: str,
    tokens_in: int,
    tokens_out: int,
    latency_ms: int | None,
    ok: bool,
    error_code: str | None = None,
    fallback: bool = False,
    run_id: str | None = None,
    agent_id: str | None = None,
    conversation_id: str | None = None,
    workspace_id: str | None = None,
    purpose: str | None = None,
) -> LlmUsage:
    row = LlmUsage(
        ts=now_iso(),
        provider_id=provider.id,
        model=model,
        role=role,
        tokens_in=tokens_in,
        tokens_out=tokens_out,
        cost_usd=cost_usd(provider, model, tokens_in, tokens_out),
        latency_ms=latency_ms,
        ok=1 if ok else 0,
        error_code=error_code,
        fallback=1 if fallback else 0,
        run_id=run_id,
        agent_id=agent_id,
        task_id=None,
        conversation_id=conversation_id,
        workspace_id=workspace_id,
        purpose=purpose,
    )
    session.add(row)
    await session.flush()
    return row


async def month_start_utc(session: AsyncSession, now: datetime | None = None) -> str:
    user = await get_user(session)
    tz = ZoneInfo(user.timezone)
    local = (now or utcnow()).astimezone(tz)
    start_local = local.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    return to_iso(start_local.astimezone(UTC))


async def spent_since(
    session: AsyncSession, since: str, provider_id: str | None = None, purpose: str | None = None
) -> float:
    query = select(func.coalesce(func.sum(LlmUsage.cost_usd), 0.0)).where(LlmUsage.ts >= since)
    if provider_id is not None:
        query = query.where(LlmUsage.provider_id == provider_id)
    if purpose is not None:
        query = query.where(LlmUsage.purpose == purpose)
    return float(await session.scalar(query) or 0.0)


@dataclass
class Budget:
    scope: str  # "global" | provider id
    limit_usd: float | None
    spent_usd: float

    @property
    def ratio(self) -> float | None:
        if self.limit_usd is None:
            return None
        if self.limit_usd <= 0:  # a zero budget means "no paid calls at all"
            return float("inf")
        return self.spent_usd / self.limit_usd

    @property
    def state(self) -> str:
        ratio = self.ratio
        if ratio is None:
            return "unlimited"
        if ratio >= 1:
            return "exceeded"
        if ratio >= WARN_RATIO:
            return "warning"
        return "ok"

    def as_dict(self) -> dict[str, Any]:
        return {
            "scope": self.scope,
            "limit_usd": self.limit_usd,
            "spent_usd": round(self.spent_usd, 4),
            "ratio": None if self.ratio is None else round(min(self.ratio, 999.0), 4),
            "state": self.state,
        }


async def openai_outside_chat(session: AsyncSession) -> tuple[str | None, float]:
    """F-35: OpenAI spending this month that has no ``llm_usage`` row — the live conversation and
    OpenAI speech recognition — and the provider whose key they use. It counts in that provider's
    budget and in the global one."""
    from app.voice import service as voice_svc
    from app.voice import talk as talk_svc

    provider = await voice_svc.openai_provider(session)
    talk = (await talk_svc.read_usage(session)).usd
    voice = await voice_svc.read_usage(session)
    prices = await voice_svc.read_settings(session)
    stt = voice.seconds("openai") / 3600 * float(prices[voice_svc.PRICE_KEYS["openai"]])
    return (provider.id if provider else None), talk + stt


async def budgets(session: AsyncSession, provider: Provider | None) -> list[Budget]:
    since = await month_start_utc(session)
    global_limit = await get_value(session, GLOBAL_BUDGET_KEY)
    voice_provider, voice_usd = await openai_outside_chat(session)
    result = [
        Budget(
            "global",
            float(global_limit) if global_limit is not None else None,
            await spent_since(session, since) + voice_usd,
        )
    ]
    if provider is not None:
        extra = voice_usd if provider.id == voice_provider else 0.0
        result.append(
            Budget(
                provider.id,
                provider.monthly_budget_usd,
                await spent_since(session, since, provider.id) + extra,
            )
        )
    return result


async def openai_over_budget(session: AsyncSession) -> bool:
    """F-35: the global AI budget or the budget of the OpenAI provider used for voice is spent:
    the live conversation and OpenAI recognition stop, like chat requests."""
    from app.voice import service as voice_svc

    provider = await voice_svc.openai_provider(session)
    return any(b.state == "exceeded" for b in await budgets(session, provider))


async def ensure_within_budget(session: AsyncSession, provider: Provider) -> list[Budget]:
    """Raise ``budget_exceeded`` at 100%; return budgets in the warning band (≥ 80%)."""
    current = await budgets(session, provider)
    for budget in current:
        if budget.state == "exceeded":
            raise ApiError(
                429,
                "budget_exceeded",
                "Monthly AI budget reached; raise it in Settings → AI Providers",
                budget.as_dict(),
            )
    return [b for b in current if b.state == "warning"]


async def summary(session: AsyncSession, period: str, group_by: str) -> list[dict[str, Any]]:
    now = utcnow()
    if period == "day":
        since = to_iso(datetime(now.year, now.month, now.day, tzinfo=UTC))
    else:
        since = await month_start_utc(session, now)
    column = {
        "provider": LlmUsage.provider_id,
        "model": LlmUsage.model,
        "role": LlmUsage.role,
        "workspace": LlmUsage.workspace_id,
    }[group_by]
    rows = await session.execute(
        select(
            column,
            func.count(),
            func.sum(LlmUsage.tokens_in),
            func.sum(LlmUsage.tokens_out),
            func.coalesce(func.sum(LlmUsage.cost_usd), 0.0),
            func.sum(func.iif(LlmUsage.cost_usd.is_(None), 1, 0)),
        )
        .where(LlmUsage.ts >= since)
        .group_by(column)
        .order_by(column)
    )
    return [
        {
            "key": key,
            "calls": calls,
            "tokens_in": tokens_in or 0,
            "tokens_out": tokens_out or 0,
            "cost_usd": round(cost or 0.0, 4),
            "cost_unknown_calls": unknown or 0,
        }
        for key, calls, tokens_in, tokens_out, cost, unknown in rows.all()
    ]
