from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.api.deps import get_auth_user
from src.core.database import get_db
from src.models.settings import WorkspaceSettings
from src.models.user import User
from src.schemas.settings import WorkspaceSettingsResponse, WorkspaceSettingsUpdate

router = APIRouter(prefix="/settings", tags=["Settings"])


async def get_or_create_workspace_settings(db: AsyncSession, user_id: object) -> WorkspaceSettings:
    result = await db.execute(select(WorkspaceSettings).where(WorkspaceSettings.user_id == user_id))
    ws = result.scalar_one_or_none()
    if ws is None:
        ws = WorkspaceSettings(
            user_id=user_id,
            workspace_name="Raygust Workspace",
            primary_provider="openai",
            temperature=0.2,
            top_k=5,
        )
        db.add(ws)
        await db.commit()
        await db.refresh(ws)
    return ws


@router.get("", response_model=WorkspaceSettingsResponse)
async def get_settings(
    current_user: User = Depends(get_auth_user),
    db: AsyncSession = Depends(get_db),
) -> WorkspaceSettings:
    return await get_or_create_workspace_settings(db, current_user.id)


@router.patch("", response_model=WorkspaceSettingsResponse)
async def update_settings(
    payload: WorkspaceSettingsUpdate,
    current_user: User = Depends(get_auth_user),
    db: AsyncSession = Depends(get_db),
) -> WorkspaceSettings:
    ws = await get_or_create_workspace_settings(db, current_user.id)

    if payload.workspace_name is not None:
        ws.workspace_name = payload.workspace_name.strip()
    if payload.primary_provider is not None:
        ws.primary_provider = payload.primary_provider
    if payload.temperature is not None:
        ws.temperature = payload.temperature
    if payload.top_k is not None:
        ws.top_k = payload.top_k

    await db.commit()
    await db.refresh(ws)
    return ws
