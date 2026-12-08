from typing import Any


class RaygustError(Exception):
    """Base exception for all Raygust SDK errors."""

    def __init__(
        self,
        message: str,
        *,
        status_code: int | None = None,
        detail: Any = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.detail = detail


class AuthenticationError(RaygustError):
    """Raised on HTTP 401 Unauthorized."""


class ForbiddenError(RaygustError):
    """Raised on HTTP 403 Forbidden."""


class NotFoundError(RaygustError):
    """Raised on HTTP 404 Not Found."""


class ValidationError(RaygustError):
    """Raised on HTTP 400 Bad Request or 422 Unprocessable Entity."""


class RateLimitError(RaygustError):
    """Raised on HTTP 429 Too Many Requests."""

    def __init__(
        self,
        message: str,
        *,
        status_code: int = 429,
        detail: Any = None,
        retry_after: float | None = None,
    ) -> None:
        super().__init__(message, status_code=status_code, detail=detail)
        self.retry_after = retry_after


class ServerError(RaygustError):
    """Raised on HTTP 5xx server failures."""


class NetworkError(RaygustError):
    """Raised on network connection or timeout failures."""
