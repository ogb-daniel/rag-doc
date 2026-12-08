import uuid
from datetime import datetime, timezone
from typing import Any

from fastapi import Depends, HTTPException, Request, Security, status
from fastapi.security import OAuth2PasswordBearer
from fastapi.security.api_key import APIKeyHeader
from jose import JWTError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.database import get_db
from src.core.redis_store import auth_state_store
from src.core.security import decode_access_token
from src.models.api_key import APIKey
from src.models.user import User

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/v1/auth/login", auto_error=False)
api_key_header = APIKeyHeader(name="X-API-Key", auto_error=False)


def extract_bearer_or_cookie_token(request: Request, bearer_token: str | None = None) -> str | None:
    if bearer_token:
        return bearer_token
    auth_header = request.headers.get("Authorization")
    if auth_header and auth_header.startswith("Bearer "):
        return str(auth_header.split(" ", 1)[1].strip())
    cookie_token = request.cookies.get(settings.AUTH_COOKIE_NAME)
    if cookie_token:
        return str(cookie_token)
    return None


async def get_current_user(
    request: Request,
    token: str | None = Depends(oauth2_scheme),
    db: AsyncSession = Depends(get_db),
) -> User:
    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Could not validate credentials",
        headers={"WWW-Authenticate": "Bearer"},
    )
    resolved_token = extract_bearer_or_cookie_token(request, token)
    if not resolved_token:
        raise credentials_exception

    try:
        payload = decode_access_token(resolved_token)
        user_id_raw: str | None = payload.get("sub")
        jti: str | None = payload.get("jti")
        token_ver: int = int(payload.get("ver", 0))
        if user_id_raw is None:
            raise credentials_exception
        user_uuid = uuid.UUID(user_id_raw)
    except (JWTError, ValueError) as e:
        raise credentials_exception from e

    if await auth_state_store.is_token_revoked(jti):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token has been revoked",
            headers={"WWW-Authenticate": "Bearer"},
        )

    result = await db.execute(select(User).where(User.id == user_uuid))
    user = result.scalar_one_or_none()
    if user is None or not user.is_active:
        raise credentials_exception

    if user.token_version != token_ver:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Session invalidated; please sign in again",
            headers={"WWW-Authenticate": "Bearer"},
        )

    return user


async def get_api_key_user(
    api_key_header_val: str | None = Security(api_key_header),
    db: AsyncSession = Depends(get_db),
) -> User:
    if not api_key_header_val:
        raise HTTPException(status_code=401, detail="Missing X-API-Key header")

    result = await db.execute(select(APIKey).where(APIKey.is_active))
    all_keys = result.scalars().all()
    from src.api.v1.api_keys import pwd_context

    matching_key: APIKey | None = None
    for key_record in all_keys:
        if pwd_context.verify(api_key_header_val[:72], key_record.key_hash):
            matching_key = key_record
            break

    if not matching_key:
        raise HTTPException(status_code=401, detail="Invalid API Key")

    matching_key.last_used_at = datetime.now(timezone.utc)
    result_user = await db.execute(select(User).where(User.id == matching_key.user_id))
    user = result_user.scalar_one_or_none()
    if not user or not user.is_active:
        raise HTTPException(status_code=401, detail="User not found or inactive")
    await db.commit()
    return user


async def get_auth_user(request: Request, db: AsyncSession = Depends(get_db)) -> Any:
    api_key_val = request.headers.get("X-API-Key")
    if api_key_val:
        return await get_api_key_user(api_key_val, db)

    resolved_token = extract_bearer_or_cookie_token(request)
    if resolved_token:
        return await get_current_user(request, resolved_token, db)

    raise HTTPException(status_code=401, detail="Not authenticated. Provide a Bearer token or X-API-Key.")
