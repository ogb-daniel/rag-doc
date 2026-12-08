import hashlib
import hmac
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

from jose import JWTError, jwt
from passlib.context import CryptContext

from src.core.config import settings

# Note: bcrypt is currently used across existing accounts for backward compatibility.
# TODO(security): Add optional MFA (TOTP/WebAuthn) and HaveIBeenPwned leaked-password checks.
pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")

EXPECTED_JWT_ALGORITHM = "HS256"


def hash_password(password: str) -> str:
    return str(pwd_context.hash(password[:72]))


def verify_password(plain_password: str, hashed_password: str) -> bool:
    if not hashed_password or hashed_password.startswith("!oauth:"):
        return False
    return bool(pwd_context.verify(plain_password[:72], hashed_password))


def make_unusable_password() -> str:
    return f"!oauth:{uuid.uuid4().hex}"


def sha256_hex(raw: str) -> str:
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def constant_time_equals(a: str, b: str) -> bool:
    return hmac.compare_digest(a.encode("utf-8"), b.encode("utf-8"))


def create_access_token(
    subject: str,
    expires_delta: timedelta | None = None,
    token_version: int = 0,
) -> str:
    now = datetime.now(timezone.utc)
    expire = now + (
        expires_delta if expires_delta is not None else timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)
    )
    to_encode: dict[str, Any] = {
        "sub": str(subject),
        "exp": expire,
        "iat": int(now.timestamp()),
        "jti": str(uuid.uuid4()),
        "ver": token_version,
    }
    return str(jwt.encode(to_encode, settings.JWT_SECRET_KEY, algorithm=EXPECTED_JWT_ALGORITHM))


def decode_access_token(token: str) -> dict[str, Any]:
    """Decode and verify a JWT using a hardcoded expected algorithm (never 'none' or header-derived)."""
    header = jwt.get_unverified_header(token)
    if header.get("alg") != EXPECTED_JWT_ALGORITHM:
        raise JWTError("Unexpected JWT algorithm")
    payload: dict[str, Any] = jwt.decode(
        token,
        settings.JWT_SECRET_KEY,
        algorithms=[EXPECTED_JWT_ALGORITHM],
    )
    return payload
