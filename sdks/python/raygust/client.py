from types import TracebackType

import httpx

from raygust._http import (
    DEFAULT_BASE_URL,
    DEFAULT_TIMEOUT,
    AsyncHTTPTransport,
    SyncHTTPTransport,
    build_auth_headers,
    validate_base_url,
)
from raygust.models import HealthResponse
from raygust.resources import (
    AsyncChatResource,
    AsyncConversationsResource,
    AsyncDocumentsResource,
    AsyncMetricsResource,
    AsyncSearchResource,
    AsyncSettingsResource,
    ChatResource,
    ConversationsResource,
    DocumentsResource,
    MetricsResource,
    SearchResource,
    SettingsResource,
)


class RaygustClient:
    """Synchronous client for the Raygust Multi-LLM RAG API."""

    def __init__(
        self,
        api_key: str | None = None,
        *,
        access_token: str | None = None,
        base_url: str = DEFAULT_BASE_URL,
        timeout: float = DEFAULT_TIMEOUT,
        http_client: httpx.Client | None = None,
    ) -> None:
        self.base_url = validate_base_url(base_url)
        headers = build_auth_headers(api_key, access_token)
        self._http = SyncHTTPTransport(
            base_url=self.base_url,
            headers=headers,
            timeout=timeout,
            http_client=http_client,
        )
        self.chat = ChatResource(self._http)
        self.conversations = ConversationsResource(self._http)
        self.documents = DocumentsResource(self._http)
        self.settings = SettingsResource(self._http)
        self.metrics = MetricsResource(self._http)
        self.search = SearchResource(self._http)

    def health(self) -> HealthResponse:
        data = self._http.request("GET", "/api/v1/health")
        return HealthResponse.model_validate(data)

    def close(self) -> None:
        self._http.close()

    def __enter__(self) -> "RaygustClient":
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        self.close()

    def __repr__(self) -> str:
        return f"RaygustClient(base_url={self.base_url!r})"


class AsyncRaygustClient:
    """Asynchronous client for the Raygust Multi-LLM RAG API."""

    def __init__(
        self,
        api_key: str | None = None,
        *,
        access_token: str | None = None,
        base_url: str = DEFAULT_BASE_URL,
        timeout: float = DEFAULT_TIMEOUT,
        http_client: httpx.AsyncClient | None = None,
    ) -> None:
        self.base_url = validate_base_url(base_url)
        headers = build_auth_headers(api_key, access_token)
        self._http = AsyncHTTPTransport(
            base_url=self.base_url,
            headers=headers,
            timeout=timeout,
            http_client=http_client,
        )
        self.chat = AsyncChatResource(self._http)
        self.conversations = AsyncConversationsResource(self._http)
        self.documents = AsyncDocumentsResource(self._http)
        self.settings = AsyncSettingsResource(self._http)
        self.metrics = AsyncMetricsResource(self._http)
        self.search = AsyncSearchResource(self._http)

    async def health(self) -> HealthResponse:
        data = await self._http.request("GET", "/api/v1/health")
        return HealthResponse.model_validate(data)

    async def aclose(self) -> None:
        await self._http.aclose()

    async def __aenter__(self) -> "AsyncRaygustClient":
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        await self.aclose()

    def __repr__(self) -> str:
        return f"AsyncRaygustClient(base_url={self.base_url!r})"
