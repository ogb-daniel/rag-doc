import logging
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from jose import JWTError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.api.deps import extract_bearer_or_cookie_token, get_current_user
from src.core.config import settings
from src.core.database import get_db
from src.core.files import safe_delete_uploaded_file
from src.core.redis_store import auth_state_store
from src.core.security import decode_access_token
from src.models.document import Document
from src.models.user import User
from src.schemas.user import UserProfileUpdate, UserResponse
from src.services.qdrant_service import qdrant_service

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/users", tags=["Users"])


@router.get("/me", response_model=UserResponse)
async def get_me(current_user: User = Depends(get_current_user)) -> User:
    return current_user


@router.patch("/me", response_model=UserResponse)
async def update_me(
    payload: UserProfileUpdate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> User:
    cleaned = payload.display_name.strip()
    if not cleaned:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Display name cannot be blank")
    current_user.display_name = cleaned
    await db.commit()
    await db.refresh(current_user)
    return current_user


@router.delete("/me", status_code=status.HTTP_204_NO_CONTENT)
async def delete_me(
    request: Request,
    response: Response,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> None:
    # 1. Remove local uploaded files belonging to this user
    docs_result = await db.execute(select(Document).where(Document.user_id == current_user.id))
    for doc in docs_result.scalars().all():
        safe_delete_uploaded_file(doc.file_path)

    # 2. Purge user's Qdrant vectors
    try:
        qdrant_service.delete_by_user_id(current_user.id)
    except Exception:
        logger.warning("Qdrant cleanup failed or skipped during account deletion for user %s", current_user.id)

    # 3. Revoke active JWT in Redis so it cannot be reused before expiry
    raw_token = extract_bearer_or_cookie_token(request)
    if raw_token:
        try:
            payload = decode_access_token(raw_token)
            jti = payload.get("jti")
            exp = int(payload.get("exp", 0))
            now_ts = int(datetime.now(timezone.utc).timestamp())
            if jti:
                await auth_state_store.revoke_token_jti(str(jti), max(1, exp - now_ts))
        except (JWTError, ValueError):
            pass

    # 4. Cascade delete user and all dependent rows in PostgreSQL
    await db.delete(current_user)
    await db.commit()
    response.delete_cookie(settings.AUTH_COOKIE_NAME)
