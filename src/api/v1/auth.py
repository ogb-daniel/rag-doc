import logging
import secrets
import uuid
from datetime import datetime, timezone
from typing import Any
from urllib.parse import urlencode, urlparse

import httpx
from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from fastapi.responses import RedirectResponse
from jose import JWTError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.api.deps import extract_bearer_or_cookie_token, get_current_user
from src.core.config import settings
from src.core.database import get_db
from src.core.redis_store import auth_state_store
from src.core.security import (
    constant_time_equals,
    create_access_token,
    decode_access_token,
    hash_password,
    make_unusable_password,
    sha256_hex,
    verify_password,
)
from src.models.user import User
from src.schemas.user import (
    ChangePasswordRequest,
    ChangePasswordResponse,
    ForgotPasswordRequest,
    OAuthExchangeRequest,
    ResendVerificationRequest,
    ResetPasswordRequest,
    StatusMessageResponse,
    TokenResponse,
    UserCreate,
    UserLogin,
    UserResponse,
    VerifyEmailRequest,
    VerifyEmailResponse,
)
from src.services.email_service import email_service

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/auth", tags=["Authentication"])

GOOGLE_AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
GOOGLE_TOKEN_URL = "https://oauth2.googleapis.com/token"
GOOGLE_USERINFO_URL = "https://openidconnect.googleapis.com/v1/userinfo"
MAX_OTP_ATTEMPTS = 5


def _generate_otp() -> str:
    return f"{secrets.randbelow(1_000_000):06d}"


def _is_allowed_redirect(url: str) -> bool:
    parsed = urlparse(url)
    allowed_origins = {settings.FRONTEND_URL.rstrip("/"), *(o.rstrip("/") for o in settings.CORS_ORIGINS)}
    if not parsed.scheme or not parsed.netloc:
        return url.startswith("/") and not url.startswith("//")
    origin = f"{parsed.scheme}://{parsed.netloc}"
    return origin in allowed_origins


async def _issue_and_send_otp(email: str) -> None:
    otp = _generate_otp()
    await auth_state_store.save_email_otp(email, sha256_hex(otp), ttl_seconds=600)
    await email_service.send_verification_otp(email, otp)


@router.post("/register", response_model=UserResponse, status_code=status.HTTP_201_CREATED)
async def register(user_in: UserCreate, db: AsyncSession = Depends(get_db)) -> User:
    normalized_email = str(user_in.email).strip().lower()
    result = await db.execute(select(User).where(User.email == normalized_email))
    if result.scalar_one_or_none():
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Email already registered")

    display_name = user_in.display_name.strip() if user_in.display_name else None
    user = User(
        email=normalized_email,
        password=hash_password(user_in.password),
        display_name=display_name,
        is_email_verified=False,
    )
    db.add(user)
    await db.commit()
    await db.refresh(user)

    await _issue_and_send_otp(user.email)
    return user


@router.post("/login", response_model=TokenResponse, status_code=status.HTTP_200_OK)
async def login(user_in: UserLogin, db: AsyncSession = Depends(get_db)) -> dict[str, Any]:
    normalized_email = str(user_in.email).strip().lower()
    result = await db.execute(select(User).where(User.email == normalized_email))
    user = result.scalar_one_or_none()
    if not user or not user.is_active or not verify_password(user_in.password, user.password):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid email or password")

    access_token = create_access_token(str(user.id), token_version=user.token_version)
    return {"access_token": access_token, "token_type": "bearer"}


@router.post("/logout", response_model=StatusMessageResponse)
async def logout(
    request: Request,
    response: Response,
    _current_user: User = Depends(get_current_user),
) -> StatusMessageResponse:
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

    response.delete_cookie(settings.AUTH_COOKIE_NAME)
    return StatusMessageResponse(message="Logged out successfully")


@router.post("/change-password", response_model=ChangePasswordResponse)
async def change_password(
    payload: ChangePasswordRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> ChangePasswordResponse:
    if not verify_password(payload.current_password, current_user.password):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Incorrect current password")
    if payload.current_password == payload.new_password:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="New password must be different from current password",
        )

    # Revoke active token JTI and increment token_version to invalidate all older sessions
    raw_token = extract_bearer_or_cookie_token(request)
    if raw_token:
        try:
            decoded = decode_access_token(raw_token)
            jti = decoded.get("jti")
            exp = int(decoded.get("exp", 0))
            now_ts = int(datetime.now(timezone.utc).timestamp())
            if jti:
                await auth_state_store.revoke_token_jti(str(jti), max(1, exp - now_ts))
        except (JWTError, ValueError):
            pass

    current_user.password = hash_password(payload.new_password)
    current_user.token_version += 1
    await db.commit()
    await db.refresh(current_user)

    fresh_token = create_access_token(str(current_user.id), token_version=current_user.token_version)
    return ChangePasswordResponse(
        message="Password updated successfully",
        access_token=fresh_token,
    )


@router.post("/verify-email", response_model=VerifyEmailResponse)
async def verify_email(
    payload: VerifyEmailRequest,
    db: AsyncSession = Depends(get_db),
) -> VerifyEmailResponse:
    normalized_email = str(payload.email).strip().lower()
    stored_hash = await auth_state_store.get_email_otp(normalized_email)
    if not stored_hash:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid or expired verification code")

    attempts = await auth_state_store.increment_otp_attempts(normalized_email)
    if attempts > MAX_OTP_ATTEMPTS:
        await auth_state_store.clear_email_otp(normalized_email)
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many failed verification attempts. Please request a new code.",
        )

    candidate_hash = sha256_hex(payload.code.strip())
    if not constant_time_equals(candidate_hash, stored_hash):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid or expired verification code")

    result = await db.execute(select(User).where(User.email == normalized_email))
    user = result.scalar_one_or_none()
    if not user:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid or expired verification code")

    user.is_email_verified = True
    await db.commit()
    await auth_state_store.clear_email_otp(normalized_email)

    return VerifyEmailResponse(message="Email verified successfully", verified=True)


@router.post("/resend-verification", response_model=StatusMessageResponse)
async def resend_verification(
    payload: ResendVerificationRequest,
    db: AsyncSession = Depends(get_db),
) -> StatusMessageResponse:
    normalized_email = str(payload.email).strip().lower()
    generic_msg = "If an unverified account exists for that email, a new verification code has been sent."

    allowed = await auth_state_store.check_and_set_cooldown("resend_otp", normalized_email, cooldown_seconds=60)
    if not allowed:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Please wait 60 seconds before requesting another verification code.",
        )

    result = await db.execute(select(User).where(User.email == normalized_email))
    user = result.scalar_one_or_none()
    if user and user.is_active and not user.is_email_verified:
        await _issue_and_send_otp(user.email)

    return StatusMessageResponse(message=generic_msg)


@router.post("/forgot-password", response_model=StatusMessageResponse)
async def forgot_password(
    payload: ForgotPasswordRequest,
    db: AsyncSession = Depends(get_db),
) -> StatusMessageResponse:
    normalized_email = str(payload.email).strip().lower()
    generic_msg = "If an account exists with that email, a password reset link has been sent."

    allowed = await auth_state_store.check_and_set_cooldown("forgot_pwd", normalized_email, cooldown_seconds=60)
    if not allowed:
        return StatusMessageResponse(message=generic_msg)

    result = await db.execute(select(User).where(User.email == normalized_email))
    user = result.scalar_one_or_none()
    if user and user.is_active:
        raw_token = secrets.token_urlsafe(32)
        await auth_state_store.save_password_reset_token(sha256_hex(raw_token), str(user.id), ttl_seconds=900)
        await email_service.send_password_reset(user.email, raw_token)

    return StatusMessageResponse(message=generic_msg)


@router.post("/reset-password", response_model=StatusMessageResponse)
async def reset_password(
    payload: ResetPasswordRequest,
    db: AsyncSession = Depends(get_db),
) -> StatusMessageResponse:
    token_hash = sha256_hex(payload.token.strip())
    user_id = await auth_state_store.consume_password_reset_token(token_hash)
    if not user_id:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid or expired password reset token")

    try:
        user_uuid = uuid.UUID(user_id)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid or expired password reset token"
        ) from exc

    result = await db.execute(select(User).where(User.id == user_uuid))
    user = result.scalar_one_or_none()
    if not user or not user.is_active:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid or expired password reset token")

    user.password = hash_password(payload.new_password)
    user.token_version += 1
    await db.commit()
    return StatusMessageResponse(message="Password has been reset successfully")


@router.get("/oauth/{provider}")
async def oauth_authorize(
    provider: str,
    redirect_to: str | None = Query(default=None),
) -> RedirectResponse:
    if provider.lower() != "google":
        raise HTTPException(
            status_code=status.HTTP_501_NOT_IMPLEMENTED,
            detail="Only Google OAuth is currently enabled",
        )
    if not settings.GOOGLE_CLIENT_ID or not settings.GOOGLE_CLIENT_SECRET:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Google OAuth credentials are not configured",
        )

    default_target = f"{settings.FRONTEND_URL.rstrip('/')}/dashboard"
    target = default_target
    if redirect_to:
        if redirect_to.startswith("/") and not redirect_to.startswith("//"):
            target = f"{settings.FRONTEND_URL.rstrip('/')}{redirect_to}"
        elif _is_allowed_redirect(redirect_to):
            target = redirect_to
        else:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Disallowed redirect_to URL")

    state = secrets.token_urlsafe(32)
    await auth_state_store.save_oauth_state(state, target, ttl_seconds=600)

    params = {
        "client_id": settings.GOOGLE_CLIENT_ID,
        "redirect_uri": settings.GOOGLE_REDIRECT_URI,
        "response_type": "code",
        "scope": "openid email profile",
        "state": state,
        "access_type": "online",
        "prompt": "select_account",
    }
    return RedirectResponse(url=f"{GOOGLE_AUTH_URL}?{urlencode(params)}", status_code=status.HTTP_302_FOUND)


async def _fetch_google_oauth_profile(code: str) -> dict[str, Any]:
    async with httpx.AsyncClient(timeout=10.0) as client:
        token_resp = await client.post(
            GOOGLE_TOKEN_URL,
            data={
                "code": code,
                "client_id": settings.GOOGLE_CLIENT_ID,
                "client_secret": settings.GOOGLE_CLIENT_SECRET,
                "redirect_uri": settings.GOOGLE_REDIRECT_URI,
                "grant_type": "authorization_code",
            },
        )
        token_resp.raise_for_status()
        google_tokens = token_resp.json()

        userinfo_resp = await client.get(
            GOOGLE_USERINFO_URL,
            headers={"Authorization": f"Bearer {google_tokens['access_token']}"},
        )
        userinfo_resp.raise_for_status()
        result: dict[str, Any] = userinfo_resp.json()
        return result


@router.get("/oauth/{provider}/callback")
async def oauth_callback(
    provider: str,
    code: str = Query(...),
    state: str = Query(...),
    db: AsyncSession = Depends(get_db),
) -> RedirectResponse:
    if provider.lower() != "google":
        raise HTTPException(
            status_code=status.HTTP_501_NOT_IMPLEMENTED,
            detail="Only Google OAuth is currently enabled",
        )

    redirect_target = await auth_state_store.consume_oauth_state(state)
    if not redirect_target or not _is_allowed_redirect(redirect_target):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid or expired OAuth state")

    try:
        profile = await _fetch_google_oauth_profile(code)
    except (httpx.HTTPError, KeyError) as exc:
        logger.exception("Google OAuth token exchange failed")
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Google authentication failed") from exc

    email = str(profile.get("email", "")).strip().lower()
    sub = str(profile.get("sub", "")).strip()
    email_verified = bool(profile.get("email_verified", False))
    full_name = str(profile.get("name", "")).strip() or None

    if not email or not sub or not email_verified:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Google account must provide a verified email address",
        )

    result = await db.execute(select(User).where((User.oauth_sub == sub) | (User.email == email)))
    user = result.scalar_one_or_none()

    if user is None:
        user = User(
            email=email,
            password=make_unusable_password(),
            display_name=full_name,
            is_email_verified=True,
            oauth_provider="google",
            oauth_sub=sub,
        )
        db.add(user)
    else:
        if not user.is_active:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Account is disabled")
        user.oauth_provider = user.oauth_provider or "google"
        user.oauth_sub = user.oauth_sub or sub
        user.is_email_verified = True
        if not user.display_name and full_name:
            user.display_name = full_name

    await db.commit()
    await db.refresh(user)

    jwt_token = create_access_token(str(user.id), token_version=user.token_version)

    # Issue a short-lived one-time exchange code for cross-origin BFF setups (never put raw JWT in URL)
    one_time_code = secrets.token_urlsafe(32)
    await auth_state_store.save_oauth_exchange_code(sha256_hex(one_time_code), jwt_token, ttl_seconds=120)

    sep = "&" if "?" in redirect_target else "?"
    final_redirect = f"{redirect_target}{sep}{urlencode({'oauth_code': one_time_code})}"

    redirect_response = RedirectResponse(url=final_redirect, status_code=status.HTTP_302_FOUND)
    redirect_response.set_cookie(
        key=settings.AUTH_COOKIE_NAME,
        value=jwt_token,
        max_age=settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60,
        httponly=True,
        secure=settings.ENVIRONMENT.lower() == "production",
        samesite="lax",
        path="/",
    )
    return redirect_response


@router.post("/oauth/exchange", response_model=TokenResponse)
async def oauth_exchange_code(payload: OAuthExchangeRequest) -> TokenResponse:
    jwt_token = await auth_state_store.consume_oauth_exchange_code(sha256_hex(payload.code.strip()))
    if not jwt_token:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid or expired OAuth exchange code")
    return TokenResponse(access_token=jwt_token)
