import secrets
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, status
from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.api.deps import get_current_user
from src.api.v1.settings import get_or_create_workspace_settings
from src.core.database import get_db
from src.core.security import sha256_hex
from src.models.invitation import WorkspaceInvitation
from src.models.user import User
from src.schemas.settings import (
    WorkspaceInvitationItem,
    WorkspaceInviteRequest,
    WorkspaceInviteResponse,
)
from src.services.email_service import email_service

router = APIRouter(prefix="/workspaces", tags=["Workspaces"])


@router.post("/invites", response_model=WorkspaceInviteResponse, status_code=status.HTTP_201_CREATED)
async def create_workspace_invites(
    payload: WorkspaceInviteRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> WorkspaceInviteResponse:
    ws = await get_or_create_workspace_settings(db, current_user.id)
    inviter_label = current_user.display_name or current_user.email

    seen: set[str] = set()
    normalized_emails: list[str] = []
    for raw_email in payload.emails:
        clean = str(raw_email).strip().lower()
        if clean and clean != current_user.email.lower() and clean not in seen:
            seen.add(clean)
            normalized_emails.append(clean)

    now = datetime.now(timezone.utc)
    expires_at = now + timedelta(days=7)
    dispatched: list[tuple[str, str]] = []

    for email in normalized_emails:
        raw_token = secrets.token_urlsafe(32)
        invite = WorkspaceInvitation(
            inviter_id=current_user.id,
            email=email,
            token_hash=sha256_hex(raw_token),
            status="pending",
            expires_at=expires_at,
        )
        db.add(invite)
        dispatched.append((email, raw_token))

    await db.commit()

    for email, raw_token in dispatched:
        await email_service.send_workspace_invite(
            to_email=email,
            inviter_name=inviter_label,
            workspace_name=ws.workspace_name,
            invite_token=raw_token,
        )

    invited_list = [email for email, _ in dispatched]
    return WorkspaceInviteResponse(
        invited=invited_list,
        count=len(invited_list),
        message=f"Sent {len(invited_list)} workspace invitation(s).",
    )


@router.get("/invites", response_model=list[WorkspaceInvitationItem])
async def list_workspace_invites(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[WorkspaceInvitation]:
    result = await db.execute(
        select(WorkspaceInvitation)
        .where(WorkspaceInvitation.inviter_id == current_user.id)
        .order_by(desc(WorkspaceInvitation.created_at))
    )
    return list(result.scalars().all())
