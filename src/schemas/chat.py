import uuid
from datetime import datetime

from pydantic import BaseModel, Field


class ChatRequest(BaseModel):
    query: str = Field(..., min_length=1, max_length=16000)
    use_rag: bool = True
    conversation_id: uuid.UUID | None = None


class ChatEndpointResponse(BaseModel):
    answer: str
    model_used: str
    context_injected: bool
    conversation_id: uuid.UUID


class ConversationRenameRequest(BaseModel):
    title: str = Field(..., min_length=1, max_length=200)


class ConversationSummaryResponse(BaseModel):
    id: uuid.UUID
    title: str
    created_at: datetime
    message_count: int


class ConversationMessageResponse(BaseModel):
    role: str
    content: str
    created_at: datetime


class ConversationDetailResponse(BaseModel):
    id: uuid.UUID
    title: str
    messages: list[ConversationMessageResponse]
