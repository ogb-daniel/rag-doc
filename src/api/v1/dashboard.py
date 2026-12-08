from datetime import datetime, timezone

from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.api.deps import get_auth_user
from src.core.database import get_db
from src.models.api_key import APIKey
from src.models.chat import Conversation
from src.models.document import Document
from src.models.usage import LLMUsageLog
from src.models.user import User
from src.schemas.metrics import DashboardStatsResponse

router = APIRouter(prefix="/dashboard", tags=["Dashboard"])


@router.get("/stats", response_model=DashboardStatsResponse)
async def get_dashboard_stats(
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_auth_user),
) -> DashboardStatsResponse:
    doc_count_result = await db.execute(
        select(func.count()).select_from(Document).where(Document.user_id == current_user.id)
    )
    total_documents = int(doc_count_result.scalar() or 0)

    conv_count_result = await db.execute(
        select(func.count()).select_from(Conversation).where(Conversation.user_id == current_user.id)
    )
    total_conversations = int(conv_count_result.scalar() or 0)

    key_count_result = await db.execute(
        select(func.count()).select_from(APIKey).where(APIKey.user_id == current_user.id, APIKey.is_active)
    )
    active_api_keys = int(key_count_result.scalar() or 0)

    now = datetime.now(timezone.utc)
    month_start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    tokens_result = await db.execute(
        select(func.coalesce(func.sum(LLMUsageLog.input_tokens + LLMUsageLog.output_tokens), 0)).where(
            LLMUsageLog.user_id == current_user.id,
            LLMUsageLog.created_at >= month_start,
        )
    )
    tokens_used_month = int(tokens_result.scalar() or 0)

    return DashboardStatsResponse(
        total_documents=total_documents,
        total_conversations=total_conversations,
        active_api_keys=active_api_keys,
        tokens_used_month=tokens_used_month,
    )
