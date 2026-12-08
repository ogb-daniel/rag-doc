import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import desc, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.api.deps import get_auth_user
from src.core.database import get_db
from src.models.chat import Conversation, Message
from src.models.user import User
from src.schemas.chat import (
    ConversationDetailResponse,
    ConversationMessageResponse,
    ConversationRenameRequest,
    ConversationSummaryResponse,
)

router = APIRouter(prefix="/conversations", tags=["Conversations"])


@router.get("/", response_model=list[ConversationSummaryResponse])
async def list_conversations(
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_auth_user),
) -> list[ConversationSummaryResponse]:
    stmt = (
        select(
            Conversation.id,
            Conversation.title,
            Conversation.created_at,
            func.count(Message.id).label("message_count"),
        )
        .outerjoin(Message, Message.conversation_id == Conversation.id)
        .where(Conversation.user_id == current_user.id)
        .group_by(Conversation.id, Conversation.title, Conversation.created_at)
        .order_by(desc(Conversation.created_at))
    )
    rows = (await db.execute(stmt)).all()

    return [
        ConversationSummaryResponse(
            id=row.id,
            title=row.title,
            created_at=row.created_at,
            message_count=int(row.message_count or 0),
        )
        for row in rows
    ]


@router.get("/{conversation_id}", response_model=ConversationDetailResponse)
async def get_conversation(
    conversation_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_auth_user),
) -> ConversationDetailResponse:
    result = await db.execute(
        select(Conversation).where(Conversation.id == conversation_id, Conversation.user_id == current_user.id)
    )
    conv = result.scalar_one_or_none()
    if not conv:
        raise HTTPException(status_code=404, detail="Conversation not found")

    msg_result = await db.execute(
        select(Message).where(Message.conversation_id == conv.id).order_by(Message.created_at)
    )
    messages = msg_result.scalars().all()

    return ConversationDetailResponse(
        id=conv.id,
        title=conv.title,
        messages=[
            ConversationMessageResponse(role=m.role, content=m.content, created_at=m.created_at) for m in messages
        ],
    )


@router.patch("/{conversation_id}", response_model=ConversationSummaryResponse)
async def rename_conversation(
    conversation_id: uuid.UUID,
    payload: ConversationRenameRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_auth_user),
) -> ConversationSummaryResponse:
    cleaned_title = payload.title.strip()
    if not cleaned_title:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Conversation title cannot be blank")

    result = await db.execute(
        select(Conversation).where(Conversation.id == conversation_id, Conversation.user_id == current_user.id)
    )
    conv = result.scalar_one_or_none()
    if not conv:
        raise HTTPException(status_code=404, detail="Conversation not found")

    conv.title = cleaned_title
    await db.commit()
    await db.refresh(conv)

    count_res = await db.execute(select(func.count()).select_from(Message).where(Message.conversation_id == conv.id))
    msg_count = int(count_res.scalar() or 0)

    return ConversationSummaryResponse(
        id=conv.id,
        title=conv.title,
        created_at=conv.created_at,
        message_count=msg_count,
    )


@router.delete("/{conversation_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_conversation(
    conversation_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_auth_user),
) -> None:
    result = await db.execute(
        select(Conversation).where(Conversation.id == conversation_id, Conversation.user_id == current_user.id)
    )
    conv = result.scalar_one_or_none()
    if not conv:
        raise HTTPException(status_code=404, detail="Conversation not found")

    await db.delete(conv)
    await db.commit()
