import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel

DocumentStatus = Literal["pending", "processing", "indexed", "failed"]
ProviderType = Literal["openai", "anthropic"]
MetricsPeriod = Literal["24h", "7d", "30d"]


class ChatResponse(BaseModel):
    answer: str
    model_used: str
    context_injected: bool
    conversation_id: uuid.UUID


class ConversationSummary(BaseModel):
    id: uuid.UUID
    title: str
    created_at: datetime
    message_count: int


class ConversationMessage(BaseModel):
    role: str
    content: str
    created_at: datetime


class ConversationDetail(BaseModel):
    id: uuid.UUID
    title: str
    messages: list[ConversationMessage]


class Document(BaseModel):
    id: uuid.UUID
    filename: str
    content_type: str
    status: DocumentStatus
    chunk_count: int
    error_message: str | None = None
    created_at: datetime


class DocumentList(BaseModel):
    documents: list[Document]
    total: int


class PurgeVectorsResponse(BaseModel):
    message: str
    deleted_documents: int


class WorkspaceSettings(BaseModel):
    workspace_name: str
    primary_provider: ProviderType
    temperature: float
    top_k: int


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


class MetricsSummary(BaseModel):
    total_calls: int
    total_tokens: int
    estimated_cost: float
    fallback_rate: float
    llm_requests: list[LLMRequestPoint]
    token_usage: list[TokenUsagePoint]
    latency: list[LatencyPoint]
    cache_ratio: CacheRatioSummary


class DashboardStats(BaseModel):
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


class GlobalSearchResult(BaseModel):
    query: str
    documents: list[SearchDocumentHit]
    conversations: list[SearchConversationHit]
    api_keys: list[SearchAPIKeyHit]


class ServiceHealth(BaseModel):
    status: str
    message: str = ""


class HealthResponse(BaseModel):
    status: str
    postgres: ServiceHealth
    redis: ServiceHealth
    qdrant: ServiceHealth
