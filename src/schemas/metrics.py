import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, EmailStr, Field

MetricsPeriod = Literal["24h", "7d", "30d"]


class LLMRequestPoint(BaseModel):
    time: str
    openai: int
    anthropic: int


class TokenUsagePoint(BaseModel):
    date: str
    input_tokens: int
    output_tokens: int


class LatencyPoint(BaseModel):
    time: str
    seconds: float


class CacheRatioSummary(BaseModel):
    hits: int
    misses: int


class MetricsSummaryResponse(BaseModel):
    total_calls: int
    total_tokens: int
    estimated_cost: float
    fallback_rate: float
    llm_requests: list[LLMRequestPoint]
    token_usage: list[TokenUsagePoint]
    latency: list[LatencyPoint]
    cache_ratio: CacheRatioSummary


class DashboardStatsResponse(BaseModel):
    total_documents: int
    total_conversations: int
    active_api_keys: int
    tokens_used_month: int


class SearchDocumentHit(BaseModel):
    id: uuid.UUID
    filename: str
    status: str
    content_type: str
    created_at: datetime


class SearchConversationHit(BaseModel):
    id: uuid.UUID
    title: str
    created_at: datetime


class SearchAPIKeyHit(BaseModel):
    id: uuid.UUID
    name: str
    created_at: datetime


class GlobalSearchResponse(BaseModel):
    query: str
    documents: list[SearchDocumentHit]
    conversations: list[SearchConversationHit]
    api_keys: list[SearchAPIKeyHit]


class NewsletterSubscribeRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=120)
    email: EmailStr


class NewsletterSubscribeResponse(BaseModel):
    message: str
    email: str
    subscribed: bool = True
