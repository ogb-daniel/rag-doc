import uuid
from pathlib import Path
from typing import Any
from urllib.parse import quote

from raygust._http import AsyncHTTPTransport, SyncHTTPTransport, guess_content_type
from raygust.models import (
    ChatResponse,
    ConversationDetail,
    ConversationSummary,
    DashboardStats,
    Document,
    DocumentList,
    GlobalSearchResult,
    MetricsPeriod,
    MetricsSummary,
    ProviderType,
    PurgeVectorsResponse,
    WorkspaceSettings,
)


def _encode_id(value: str | uuid.UUID) -> str:
    return quote(str(value), safe="")


def _prepare_upload(
    file: str | Path | bytes,
    filename: str | None = None,
    content_type: str | None = None,
) -> tuple[str, bytes, str]:
    if isinstance(file, (str, Path)):
        path = Path(file)
        resolved_name = filename or path.name
        data = path.read_bytes()
    else:
        if not filename:
            raise ValueError("filename is required when uploading raw bytes")
        resolved_name = filename
        data = file
    mime = guess_content_type(resolved_name, content_type)
    return resolved_name, data, mime


# ---------------- Sync Resources ----------------


class ChatResource:
    def __init__(self, http: SyncHTTPTransport) -> None:
        self._http = http

    def send(
        self,
        query: str,
        *,
        use_rag: bool = True,
        conversation_id: str | uuid.UUID | None = None,
    ) -> ChatResponse:
        payload: dict[str, Any] = {"query": query, "use_rag": use_rag}
        if conversation_id is not None:
            payload["conversation_id"] = str(conversation_id)
        data = self._http.request("POST", "/api/v1/chat/", json=payload)
        return ChatResponse.model_validate(data)


class ConversationsResource:
    def __init__(self, http: SyncHTTPTransport) -> None:
        self._http = http

    def list(self) -> list[ConversationSummary]:
        data = self._http.request("GET", "/api/v1/conversations/")
        return [ConversationSummary.model_validate(item) for item in data]

    def get(self, conversation_id: str | uuid.UUID) -> ConversationDetail:
        data = self._http.request("GET", f"/api/v1/conversations/{_encode_id(conversation_id)}")
        return ConversationDetail.model_validate(data)

    def rename(self, conversation_id: str | uuid.UUID, title: str) -> ConversationSummary:
        data = self._http.request(
            "PATCH",
            f"/api/v1/conversations/{_encode_id(conversation_id)}",
            json={"title": title},
        )
        return ConversationSummary.model_validate(data)

    def delete(self, conversation_id: str | uuid.UUID) -> None:
        self._http.request("DELETE", f"/api/v1/conversations/{_encode_id(conversation_id)}")


class DocumentsResource:
    def __init__(self, http: SyncHTTPTransport) -> None:
        self._http = http

    def upload(
        self,
        file: str | Path | bytes,
        *,
        filename: str | None = None,
        content_type: str | None = None,
    ) -> Document:
        resolved_name, data, mime = _prepare_upload(file, filename, content_type)
        resp = self._http.request(
            "POST",
            "/api/v1/documents/upload",
            files={"file": (resolved_name, data, mime)},
        )
        return Document.model_validate(resp)

    def list(self) -> DocumentList:
        data = self._http.request("GET", "/api/v1/documents/")
        return DocumentList.model_validate(data)

    def get(self, document_id: str | uuid.UUID) -> Document:
        data = self._http.request("GET", f"/api/v1/documents/{_encode_id(document_id)}")
        return Document.model_validate(data)

    def delete(self, document_id: str | uuid.UUID) -> None:
        self._http.request("DELETE", f"/api/v1/documents/{_encode_id(document_id)}")

    def purge_vectors(self) -> PurgeVectorsResponse:
        data = self._http.request("DELETE", "/api/v1/documents/vectors")
        return PurgeVectorsResponse.model_validate(data)


class SettingsResource:
    def __init__(self, http: SyncHTTPTransport) -> None:
        self._http = http

    def get(self) -> WorkspaceSettings:
        data = self._http.request("GET", "/api/v1/settings")
        return WorkspaceSettings.model_validate(data)

    def update(
        self,
        *,
        workspace_name: str | None = None,
        primary_provider: ProviderType | None = None,
        temperature: float | None = None,
        top_k: int | None = None,
    ) -> WorkspaceSettings:
        payload: dict[str, Any] = {}
        if workspace_name is not None:
            payload["workspace_name"] = workspace_name
        if primary_provider is not None:
            payload["primary_provider"] = primary_provider
        if temperature is not None:
            payload["temperature"] = temperature
        if top_k is not None:
            payload["top_k"] = top_k
        data = self._http.request("PATCH", "/api/v1/settings", json=payload)
        return WorkspaceSettings.model_validate(data)


class MetricsResource:
    def __init__(self, http: SyncHTTPTransport) -> None:
        self._http = http

    def summary(self, period: MetricsPeriod = "7d") -> MetricsSummary:
        data = self._http.request("GET", "/api/v1/metrics/summary", params={"period": period})
        return MetricsSummary.model_validate(data)

    def dashboard_stats(self) -> DashboardStats:
        data = self._http.request("GET", "/api/v1/dashboard/stats")
        return DashboardStats.model_validate(data)


class SearchResource:
    def __init__(self, http: SyncHTTPTransport) -> None:
        self._http = http

    def query(self, q: str, *, limit: int = 5) -> GlobalSearchResult:
        data = self._http.request("GET", "/api/v1/search", params={"q": q, "limit": limit})
        return GlobalSearchResult.model_validate(data)


# ---------------- Async Resources ----------------


class AsyncChatResource:
    def __init__(self, http: AsyncHTTPTransport) -> None:
        self._http = http

    async def send(
        self,
        query: str,
        *,
        use_rag: bool = True,
        conversation_id: str | uuid.UUID | None = None,
    ) -> ChatResponse:
        payload: dict[str, Any] = {"query": query, "use_rag": use_rag}
        if conversation_id is not None:
            payload["conversation_id"] = str(conversation_id)
        data = await self._http.request("POST", "/api/v1/chat/", json=payload)
        return ChatResponse.model_validate(data)


class AsyncConversationsResource:
    def __init__(self, http: AsyncHTTPTransport) -> None:
        self._http = http

    async def list(self) -> list[ConversationSummary]:
        data = await self._http.request("GET", "/api/v1/conversations/")
        return [ConversationSummary.model_validate(item) for item in data]

    async def get(self, conversation_id: str | uuid.UUID) -> ConversationDetail:
        data = await self._http.request("GET", f"/api/v1/conversations/{_encode_id(conversation_id)}")
        return ConversationDetail.model_validate(data)

    async def rename(self, conversation_id: str | uuid.UUID, title: str) -> ConversationSummary:
        data = await self._http.request(
            "PATCH",
            f"/api/v1/conversations/{_encode_id(conversation_id)}",
            json={"title": title},
        )
        return ConversationSummary.model_validate(data)

    async def delete(self, conversation_id: str | uuid.UUID) -> None:
        await self._http.request("DELETE", f"/api/v1/conversations/{_encode_id(conversation_id)}")


class AsyncDocumentsResource:
    def __init__(self, http: AsyncHTTPTransport) -> None:
        self._http = http

    async def upload(
        self,
        file: str | Path | bytes,
        *,
        filename: str | None = None,
        content_type: str | None = None,
    ) -> Document:
        resolved_name, data, mime = _prepare_upload(file, filename, content_type)
        resp = await self._http.request(
            "POST",
            "/api/v1/documents/upload",
            files={"file": (resolved_name, data, mime)},
        )
        return Document.model_validate(resp)

    async def list(self) -> DocumentList:
        data = await self._http.request("GET", "/api/v1/documents/")
        return DocumentList.model_validate(data)

    async def get(self, document_id: str | uuid.UUID) -> Document:
        data = await self._http.request("GET", f"/api/v1/documents/{_encode_id(document_id)}")
        return Document.model_validate(data)

    async def delete(self, document_id: str | uuid.UUID) -> None:
        await self._http.request("DELETE", f"/api/v1/documents/{_encode_id(document_id)}")

    async def purge_vectors(self) -> PurgeVectorsResponse:
        data = await self._http.request("DELETE", "/api/v1/documents/vectors")
        return PurgeVectorsResponse.model_validate(data)


class AsyncSettingsResource:
    def __init__(self, http: AsyncHTTPTransport) -> None:
        self._http = http

    async def get(self) -> WorkspaceSettings:
        data = await self._http.request("GET", "/api/v1/settings")
        return WorkspaceSettings.model_validate(data)

    async def update(
        self,
        *,
        workspace_name: str | None = None,
        primary_provider: ProviderType | None = None,
        temperature: float | None = None,
        top_k: int | None = None,
    ) -> WorkspaceSettings:
        payload: dict[str, Any] = {}
        if workspace_name is not None:
            payload["workspace_name"] = workspace_name
        if primary_provider is not None:
            payload["primary_provider"] = primary_provider
        if temperature is not None:
            payload["temperature"] = temperature
        if top_k is not None:
            payload["top_k"] = top_k
        data = await self._http.request("PATCH", "/api/v1/settings", json=payload)
        return WorkspaceSettings.model_validate(data)


class AsyncMetricsResource:
    def __init__(self, http: AsyncHTTPTransport) -> None:
        self._http = http

    async def summary(self, period: MetricsPeriod = "7d") -> MetricsSummary:
        data = await self._http.request("GET", "/api/v1/metrics/summary", params={"period": period})
        return MetricsSummary.model_validate(data)

    async def dashboard_stats(self) -> DashboardStats:
        data = await self._http.request("GET", "/api/v1/dashboard/stats")
        return DashboardStats.model_validate(data)


class AsyncSearchResource:
    def __init__(self, http: AsyncHTTPTransport) -> None:
        self._http = http

    async def query(self, q: str, *, limit: int = 5) -> GlobalSearchResult:
        data = await self._http.request("GET", "/api/v1/search", params={"q": q, "limit": limit})
        return GlobalSearchResult.model_validate(data)
