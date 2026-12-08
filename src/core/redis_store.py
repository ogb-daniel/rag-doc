import logging
from datetime import datetime, timedelta, timezone
from typing import Any

import redis.asyncio as redis

from src.core.config import settings

logger = logging.getLogger(__name__)


class AuthStateStore:
    """Async Redis-backed ephemeral store for token revocation, OTPs, OAuth states, and cache telemetry."""

    def __init__(self) -> None:
        self._client: Any = None

    @property
    def client(self) -> Any:
        if self._client is None:
            self._client = redis.from_url(
                settings.redis_url(db=1),
                encoding="utf-8",
                decode_responses=True,
            )
        return self._client

    def set_client(self, custom_client: Any) -> None:
        self._client = custom_client

    # --- JWT Revocation ---
    async def revoke_token_jti(self, jti: str, ttl_seconds: int) -> None:
        ttl = max(1, ttl_seconds)
        await self.client.set(f"auth:blacklist:{jti}", "1", ex=ttl)

    async def is_token_revoked(self, jti: str | None) -> bool:
        if not jti:
            return False
        try:
            val = await self.client.get(f"auth:blacklist:{jti}")
            return val is not None
        except Exception:
            logger.exception("Redis unavailable while checking JWT blacklist; failing closed")
            return True

    # --- Email Verification OTP ---
    async def save_email_otp(self, email: str, code_hash: str, ttl_seconds: int = 600) -> None:
        norm = email.strip().lower()
        await self.client.set(f"auth:otp:{norm}", code_hash, ex=ttl_seconds)
        await self.client.delete(f"auth:otp_attempts:{norm}")

    async def get_email_otp(self, email: str) -> str | None:
        norm = email.strip().lower()
        result = await self.client.get(f"auth:otp:{norm}")
        return str(result) if result is not None else None

    async def increment_otp_attempts(self, email: str, ttl_seconds: int = 600) -> int:
        norm = email.strip().lower()
        key = f"auth:otp_attempts:{norm}"
        count = int(await self.client.incr(key))
        if count == 1:
            await self.client.expire(key, ttl_seconds)
        return count

    async def clear_email_otp(self, email: str) -> None:
        norm = email.strip().lower()
        await self.client.delete(f"auth:otp:{norm}", f"auth:otp_attempts:{norm}")

    # --- Cooldowns (OTP Resend & Forgot Password) ---
    async def check_and_set_cooldown(self, scope: str, identifier: str, cooldown_seconds: int = 60) -> bool:
        """Returns True if action is allowed, False if still in cooldown."""
        key = f"auth:cooldown:{scope}:{identifier.strip().lower()}"
        was_set = await self.client.set(key, "1", ex=cooldown_seconds, nx=True)
        return bool(was_set)

    # --- Password Reset Tokens ---
    async def save_password_reset_token(self, token_hash: str, user_id: str, ttl_seconds: int = 900) -> None:
        await self.client.set(f"auth:pwd_reset:{token_hash}", user_id, ex=ttl_seconds)

    async def consume_password_reset_token(self, token_hash: str) -> str | None:
        key = f"auth:pwd_reset:{token_hash}"
        user_id = await self.client.get(key)
        if user_id is not None:
            await self.client.delete(key)
            return str(user_id)
        return None

    # --- OAuth State & One-Time Code Exchange ---
    async def save_oauth_state(self, state: str, redirect_target: str, ttl_seconds: int = 600) -> None:
        await self.client.set(f"auth:oauth_state:{state}", redirect_target, ex=ttl_seconds)

    async def consume_oauth_state(self, state: str) -> str | None:
        key = f"auth:oauth_state:{state}"
        target = await self.client.get(key)
        if target is not None:
            await self.client.delete(key)
            return str(target)
        return None

    async def save_oauth_exchange_code(self, code_hash: str, jwt_token: str, ttl_seconds: int = 120) -> None:
        await self.client.set(f"auth:oauth_code:{code_hash}", jwt_token, ex=ttl_seconds)

    async def consume_oauth_exchange_code(self, code_hash: str) -> str | None:
        key = f"auth:oauth_code:{code_hash}"
        token = await self.client.get(key)
        if token is not None:
            await self.client.delete(key)
            return str(token)
        return None

    # --- Per-User Hourly Embedding Cache Hit/Miss Counters ---
    async def record_cache_event(self, user_id: str, hit: bool) -> None:
        try:
            hour_bucket = datetime.now(timezone.utc).strftime("%Y%m%d%H")
            field = "hits" if hit else "misses"
            key = f"metrics:cache:{user_id}:{hour_bucket}:{field}"
            count = int(await self.client.incr(key))
            if count == 1:
                await self.client.expire(key, 60 * 60 * 24 * 32)  # 32 days
        except Exception:
            logger.debug("Skipping per-user cache telemetry write (Redis unavailable)")

    async def get_cache_ratio(self, user_id: str, hours: int) -> tuple[int, int]:
        try:
            now = datetime.now(timezone.utc)
            hit_keys: list[str] = []
            miss_keys: list[str] = []
            for offset in range(hours):
                bucket = (now - timedelta(hours=offset)).strftime("%Y%m%d%H")
                hit_keys.append(f"metrics:cache:{user_id}:{bucket}:hits")
                miss_keys.append(f"metrics:cache:{user_id}:{bucket}:misses")

            hit_vals = await self.client.mget(hit_keys) if hit_keys else []
            miss_vals = await self.client.mget(miss_keys) if miss_keys else []
            hits = sum(int(v) for v in hit_vals if v is not None)
            misses = sum(int(v) for v in miss_vals if v is not None)
            return hits, misses
        except Exception:
            logger.debug("Redis unavailable while reading cache ratio; returning (0, 0)")
            return 0, 0


auth_state_store = AuthStateStore()
