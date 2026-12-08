import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, EmailStr, Field

ProviderType = Literal["openai", "anthropic"]


class WorkspaceSettingsResponse(BaseModel):
    workspace_name: str
    primary_provider: ProviderType
    temperature: float
    top_k: int

    model_config = {"from_attributes": True}


class WorkspaceSettingsUpdate(BaseModel):
    workspace_name: str | None = Field(default=None, min_length=1, max_length=120)
    primary_provider: ProviderType | None = None
    temperature: float | None = Field(default=None, ge=0.0, le=1.0)
    top_k: int | None = Field(default=None, ge=1, le=20)


class WorkspaceInviteRequest(BaseModel):
    emails: list[EmailStr] = Field(..., min_length=1, max_length=20)


class WorkspaceInviteResponse(BaseModel):
    invited: list[str]
    count: int
    message: str


class WorkspaceInvitationItem(BaseModel):
    id: uuid.UUID
    email: str
    status: str
    created_at: datetime
    expires_at: datetime

    model_config = {"from_attributes": True}
