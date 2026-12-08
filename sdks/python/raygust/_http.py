import os
from typing import Any
from urllib.parse import urlparse

import httpx

from raygust.exceptions import (
    AuthenticationError,
    ForbiddenError,
    NetworkError,
    NotFoundError,
    RateLimitError,
    RaygustError,
    ServerError,
    ValidationError,
)

DEFAULT_BASE_URL = "http://localhost:8000"
DEFAULT_TIMEOUT = 60.0

EXTENSION_MIME_MAP: dict[str, str] = {
    ".pdf": "application/pdf",
    ".txt": "text/plain",
    ".md": "text/markdown",
    ".markdown": "text/markdown",
}


def validate_base_url(base_url: str) -> str:
    cleaned = base_url.strip().rstrip("/")
    parsed = urlparse(cleaned)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise ValueError(f"Invalid base_url: {base_url!r}. Expected http:// or https:// URL.")
    return cleaned


def build_auth_headers(api_key: str | None, access_token: str | None) -> dict[str, str]:
    resolved_key = api_key or os.getenv("RAYGUST_API_KEY")
    headers: dict[str, str] = {"Accept": "application/json"}
    if resolved_key:
        headers["X-API-Key"] = resolved_key
    elif access_token:
        headers["Authorization"] = f"Bearer {access_token}"
    else:
        raise AuthenticationError(
            "Missing credentials. Pass api_key, access_token, or set RAYGUST_API_KEY.",
            status_code=401,
        )
    return headers


def guess_content_type(filename: str, explicit: str | None = None) -> str:
    if explicit:
        return explicit
    _, ext = os.path.splitext(filename.lower())
    return EXTENSION_MIME_MAP.get(ext, "application/octet-stream")


def raise_for_response(response: httpx.Response) -> None:
    if response.is_success:
        return

    detail: Any = None
    message = f"Raygust API error (HTTP {response.status_code})"
    try:
        body = response.json()
        if isinstance(body, dict):
            detail = body.get("detail", body)
            if isinstance(detail, str):
                message = detail
    except Exception:
        detail = response.text or response.reason_phrase

    status = response.status_code
    if status == 401:
        raise AuthenticationError(message, status_code=status, detail=detail)
    if status == 403:
        raise ForbiddenError(message, status_code=status, detail=detail)
    if status == 404:
        raise NotFoundError(message, status_code=status, detail=detail)
    if status in (400, 422):
        raise ValidationError(message, status_code=status, detail=detail)
    if status == 429:
        retry_after_raw = response.headers.get("Retry-After")
        retry_after: float | None = None
        if retry_after_raw:
            try:
                retry_after = float(retry_after_raw)
            except ValueError:
                retry_after = None
        raise RateLimitError(message, status_code=status, detail=detail, retry_after=retry_after)
    if status >= 500:
        raise ServerError(message, status_code=status, detail=detail)
    raise RaygustError(message, status_code=status, detail=detail)


class SyncHTTPTransport:
    def __init__(
        self,
        *,
        base_url: str,
        headers: dict[str, str],
        timeout: float = DEFAULT_TIMEOUT,
        http_client: httpx.Client | None = None,
    ) -> None:
        self._owns_client = http_client is None
        self._client = http_client or httpx.Client(
            base_url=base_url,
            headers=headers,
            timeout=timeout,
        )

    def request(self, method: str, path: str, **kwargs: Any) -> Any:
        try:
            response = self._client.request(method, path, **kwargs)
        except httpx.HTTPError as exc:
            raise NetworkError(f"Request to Raygust API failed: {exc}") from exc
        raise_for_response(response)
        if response.status_code == 204 or not response.content:
            return None
        return response.json()

    def close(self) -> None:
        if self._owns_client:
            self._client.close()


class AsyncHTTPTransport:
    def __init__(
        self,
        *,
        base_url: str,
        headers: dict[str, str],
        timeout: float = DEFAULT_TIMEOUT,
        http_client: httpx.AsyncClient | None = None,
    ) -> None:
        self._owns_client = http_client is None
        self._client = http_client or httpx.AsyncClient(
            base_url=base_url,
            headers=headers,
            timeout=timeout,
        )

    async def request(self, method: str, path: str, **kwargs: Any) -> Any:
        try:
            response = await self._client.request(method, path, **kwargs)
        except httpx.HTTPError as exc:
            raise NetworkError(f"Request to Raygust API failed: {exc}") from exc
        raise_for_response(response)
        if response.status_code == 204 or not response.content:
            return None
        return response.json()

    async def aclose(self) -> None:
        if self._owns_client:
            await self._client.aclose()
