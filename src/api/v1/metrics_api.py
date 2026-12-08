from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.api.deps import get_auth_user
from src.core.database import get_db
from src.core.redis_store import auth_state_store
from src.models.usage import LLMUsageLog
from src.models.user import User
from src.schemas.metrics import (
    CacheRatioSummary,
    LatencyPoint,
    LLMRequestPoint,
    MetricsPeriod,
    MetricsSummaryResponse,
    TokenUsagePoint,
)

router = APIRouter(prefix="/metrics", tags=["Metrics"])

# Approximate USD pricing per 1M tokens (input, output)
MODEL_PRICING_PER_1M: dict[str, tuple[float, float]] = {
    "gpt-4o-mini": (0.15, 0.60),
    "gpt-4o": (2.50, 10.00),
    "claude-3-haiku-20240307": (0.25, 1.25),
    "claude-3-5-sonnet-20241022": (3.00, 15.00),
}
DEFAULT_PRICING_PER_1M: tuple[float, float] = (0.25, 1.00)


def _estimate_log_cost(log: LLMUsageLog) -> float:
    in_rate, out_rate = MODEL_PRICING_PER_1M.get(log.model_used, DEFAULT_PRICING_PER_1M)
    return (log.input_tokens * in_rate + log.output_tokens * out_rate) / 1_000_000.0


def _build_buckets(period: MetricsPeriod, now: datetime) -> tuple[int, list[tuple[str, str]]]:
    """Return (hours_window, [(bucket_key, display_label), ...]) in chronological order."""
    if period == "24h":
        base_hour = now.replace(minute=0, second=0, microsecond=0)
        buckets = []
        for offset in range(23, -1, -1):
            dt = base_hour - timedelta(hours=offset)
            buckets.append((dt.strftime("%Y-%m-%d-%H"), dt.strftime("%H:%M")))
        return 24, buckets

    days = 7 if period == "7d" else 30
    base_day = now.replace(hour=0, minute=0, second=0, microsecond=0)
    buckets = []
    for offset in range(days - 1, -1, -1):
        dt = base_day - timedelta(days=offset)
        label = dt.strftime("%a") if period == "7d" else dt.strftime("%b %d")
        buckets.append((dt.strftime("%Y-%m-%d"), label))
    return days * 24, buckets


def _log_bucket_key(created_at: datetime, period: MetricsPeriod) -> str:
    utc_dt = created_at.astimezone(timezone.utc) if created_at.tzinfo else created_at.replace(tzinfo=timezone.utc)
    if period == "24h":
        return utc_dt.strftime("%Y-%m-%d-%H")
    return utc_dt.strftime("%Y-%m-%d")


@router.get("/summary", response_model=MetricsSummaryResponse)
async def get_metrics_summary(
    period: MetricsPeriod = Query(default="7d"),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_auth_user),
) -> MetricsSummaryResponse:
    now = datetime.now(timezone.utc)
    hours_window, buckets = _build_buckets(period, now)
    cutoff = now - timedelta(hours=hours_window)

    result = await db.execute(
        select(LLMUsageLog)
        .where(LLMUsageLog.user_id == current_user.id, LLMUsageLog.created_at >= cutoff)
        .order_by(LLMUsageLog.created_at)
    )
    logs = list(result.scalars().all())

    hits, misses = await auth_state_store.get_cache_ratio(str(current_user.id), hours_window)

    total_calls = len(logs)
    if total_calls == 0:
        return MetricsSummaryResponse(
            total_calls=0,
            total_tokens=0,
            estimated_cost=0.0,
            fallback_rate=0.0,
            llm_requests=[],
            token_usage=[],
            latency=[],
            cache_ratio=CacheRatioSummary(hits=hits, misses=misses),
        )

    total_tokens = sum(log.input_tokens + log.output_tokens for log in logs)
    estimated_cost = round(sum(_estimate_log_cost(log) for log in logs), 4)
    fallback_calls = sum(1 for log in logs if log.is_fallback)
    fallback_rate = round((fallback_calls / total_calls) * 100.0, 2)

    openai_counts: dict[str, int] = {k: 0 for k, _ in buckets}
    anthropic_counts: dict[str, int] = {k: 0 for k, _ in buckets}
    in_tokens_map: dict[str, int] = {k: 0 for k, _ in buckets}
    out_tokens_map: dict[str, int] = {k: 0 for k, _ in buckets}
    latency_sums: dict[str, float] = {k: 0.0 for k, _ in buckets}
    latency_counts: dict[str, int] = {k: 0 for k, _ in buckets}

    for log in logs:
        bkey = _log_bucket_key(log.created_at, period)
        if bkey not in openai_counts:
            continue
        if log.provider == "anthropic":
            anthropic_counts[bkey] += 1
        else:
            openai_counts[bkey] += 1
        in_tokens_map[bkey] += log.input_tokens
        out_tokens_map[bkey] += log.output_tokens
        latency_sums[bkey] += log.latency_seconds
        latency_counts[bkey] += 1

    llm_requests = [
        LLMRequestPoint(time=label, openai=openai_counts[k], anthropic=anthropic_counts[k]) for k, label in buckets
    ]
    token_usage = [
        TokenUsagePoint(date=label, input_tokens=in_tokens_map[k], output_tokens=out_tokens_map[k])
        for k, label in buckets
    ]
    latency = [
        LatencyPoint(
            time=label,
            seconds=round(latency_sums[k] / latency_counts[k], 3) if latency_counts[k] > 0 else 0.0,
        )
        for k, label in buckets
    ]

    return MetricsSummaryResponse(
        total_calls=total_calls,
        total_tokens=total_tokens,
        estimated_cost=estimated_cost,
        fallback_rate=fallback_rate,
        llm_requests=llm_requests,
        token_usage=token_usage,
        latency=latency,
        cache_ratio=CacheRatioSummary(hits=hits, misses=misses),
    )
