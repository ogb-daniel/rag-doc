from fastapi import APIRouter, Depends, Query
from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.api.deps import get_auth_user
from src.core.database import get_db
from src.models.api_key import APIKey
from src.models.chat import Conversation
from src.models.document import Document
from src.models.user import User
from src.schemas.metrics import (
    GlobalSearchResponse,
    SearchAPIKeyHit,
    SearchConversationHit,
    SearchDocumentHit,
)

router = APIRouter(prefix="/search", tags=["Search"])


def _escape_ilike(term: str) -> str:
    return term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


@router.get("", response_model=GlobalSearchResponse)
async def global_dashboard_search(
    q: str = Query(default="", max_length=120),
    limit: int = Query(default=5, ge=1, le=25),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_auth_user),
) -> GlobalSearchResponse:
    cleaned = q.strip()
    if not cleaned:
        return GlobalSearchResponse(query="", documents=[], conversations=[], api_keys=[])

    pattern = f"%{_escape_ilike(cleaned)}%"

    docs_res = await db.execute(
        select(Document)
        .where(
            Document.user_id == current_user.id,
            Document.filename.ilike(pattern, escape="\\"),
        )
        .order_by(desc(Document.created_at))
        .limit(limit)
    )
    convs_res = await db.execute(
        select(Conversation)
        .where(
            Conversation.user_id == current_user.id,
            Conversation.title.ilike(pattern, escape="\\"),
        )
        .order_by(desc(Conversation.created_at))
        .limit(limit)
    )
    keys_res = await db.execute(
        select(APIKey)
        .where(
            APIKey.user_id == current_user.id,
            APIKey.is_active,
            APIKey.name.ilike(pattern, escape="\\"),
        )
        .order_by(desc(APIKey.created_at))
        .limit(limit)
    )

    return GlobalSearchResponse(
        query=cleaned,
        documents=[
            SearchDocumentHit(
                id=d.id,
                filename=d.filename,
                status=d.status.value if hasattr(d.status, "value") else str(d.status),
                content_type=d.content_type,
                created_at=d.created_at,
            )
            for d in docs_res.scalars().all()
        ],
        conversations=[
            SearchConversationHit(id=c.id, title=c.title, created_at=c.created_at) for c in convs_res.scalars().all()
        ],
        api_keys=[SearchAPIKeyHit(id=k.id, name=k.name, created_at=k.created_at) for k in keys_res.scalars().all()],
    )
