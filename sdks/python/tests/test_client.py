import json
import uuid
from typing import Any

import httpx
import pytest
from raygust import (
    AsyncRaygustClient,
    AuthenticationError,
    NotFoundError,
    RateLimitError,
    RaygustClient,
    ServerError,
)


def _mock_handler(request: httpx.Request) -> httpx.Response:
    assert request.headers.get("X-API-Key") == "sk_test_secret_key"

    if request.method == "POST" and request.url.path == "/api/v1/chat/":
        body = json.loads(request.content.decode("utf-8"))
        return httpx.Response(
            200,
            json={
                "answer": f"Echo: {body['query']}",
                "model_used": "gpt-4o-mini",
                "context_injected": body["use_rag"],
                "conversation_id": "11111111-1111-1111-1111-111111111111",
            },
        )

    if request.method == "POST" and request.url.path == "/api/v1/documents/upload":
        return httpx.Response(
            202,
            json={
                "id": "22222222-2222-2222-2222-222222222222",
                "filename": "guide.md",
                "content_type": "text/markdown",
                "status": "pending",
                "chunk_count": 0,
                "error_message": None,
                "created_at": "2026-12-08T12:00:00Z",
            },
        )

    if request.method == "DELETE" and request.url.path == "/api/v1/documents/vectors":
        return httpx.Response(
            200,
            json={"message": "Purged", "deleted_documents": 3},
        )

    if request.method == "PATCH" and request.url.path == "/api/v1/conversations/11111111-1111-1111-1111-111111111111":
        body = json.loads(request.content.decode("utf-8"))
        return httpx.Response(
            200,
            json={
                "id": "11111111-1111-1111-1111-111111111111",
                "title": body["title"],
                "created_at": "2026-12-08T12:00:00Z",
                "message_count": 4,
            },
        )

    if request.method == "PATCH" and request.url.path == "/api/v1/settings":
        body = json.loads(request.content.decode("utf-8"))
        return httpx.Response(
            200,
            json={
                "workspace_name": body.get("workspace_name", "Raygust Workspace"),
                "primary_provider": body.get("primary_provider", "openai"),
                "temperature": body.get("temperature", 0.2),
                "top_k": body.get("top_k", 5),
            },
        )

    if request.method == "GET" and request.url.path == "/api/v1/metrics/summary":
        assert request.url.params.get("period") == "24h"
        return httpx.Response(
            200,
            json={
                "total_calls": 10,
                "total_tokens": 5000,
                "estimated_cost": 0.02,
                "fallback_rate": 10.0,
                "llm_requests": [{"time": "12:00", "openai": 9, "anthropic": 1}],
                "token_usage": [{"date": "12:00", "input_tokens": 3500, "output_tokens": 1500}],
                "latency": [{"time": "12:00", "seconds": 1.15}],
                "cache_ratio": {"hits": 7, "misses": 3},
            },
        )

    if request.method == "GET" and request.url.path == "/api/v1/search":
        return httpx.Response(
            200,
            json={
                "query": request.url.params.get("q", ""),
                "documents": [],
                "conversations": [],
                "api_keys": [],
            },
        )

    if request.url.path == "/api/v1/documents/rate-limited":
        return httpx.Response(
            429,
            headers={"Retry-After": "42"},
            json={"detail": "Too many requests"},
        )

    if request.url.path == "/api/v1/documents/missing":
        return httpx.Response(404, json={"detail": "Document not found"})

    if request.url.path == "/api/v1/documents/boom":
        return httpx.Response(500, json={"detail": "Internal server error"})

    return httpx.Response(404, json={"detail": "Not found"})


def test_sync_client_resources_and_errors(tmp_path: Any) -> None:
    transport = httpx.MockTransport(_mock_handler)
    raw_http = httpx.Client(
        base_url="https://api.raygust.dev",
        headers={"X-API-Key": "sk_test_secret_key"},
        transport=transport,
    )

    with RaygustClient(
        api_key="sk_test_secret_key", base_url="https://api.raygust.dev", http_client=raw_http
    ) as client:
        # Ensure API key never leaks in repr
        assert "sk_test_secret_key" not in repr(client)

        chat_res = client.chat.send("Hello RAG", use_rag=True)
        assert chat_res.answer == "Echo: Hello RAG"
        assert chat_res.conversation_id == uuid.UUID("11111111-1111-1111-1111-111111111111")

        sample_file = tmp_path / "guide.md"
        sample_file.write_text("# Guide\nHello", encoding="utf-8")
        doc = client.documents.upload(sample_file)
        assert doc.filename == "guide.md"
        assert doc.status == "pending"

        purge = client.documents.purge_vectors()
        assert purge.deleted_documents == 3

        renamed = client.conversations.rename(chat_res.conversation_id, "Renamed Thread")
        assert renamed.title == "Renamed Thread"
        assert renamed.message_count == 4

        ws = client.settings.update(primary_provider="anthropic", temperature=0.35, top_k=7)
        assert ws.primary_provider == "anthropic"
        assert ws.top_k == 7

        metrics = client.metrics.summary("24h")
        assert metrics.total_calls == 10
        assert metrics.cache_ratio.hits == 7

        search = client.search.query("guide")
        assert search.query == "guide"

        with pytest.raises(RateLimitError) as rl_exc:
            client.documents.get("rate-limited")
        assert rl_exc.value.retry_after == 42.0

        with pytest.raises(NotFoundError):
            client.documents.get("missing")

        with pytest.raises(ServerError):
            client.documents.get("boom")


def test_missing_credentials_raises_auth_error(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("RAYGUST_API_KEY", raising=False)
    with pytest.raises(AuthenticationError):
        RaygustClient()


@pytest.mark.asyncio
async def test_async_client_chat_and_metrics() -> None:
    transport = httpx.MockTransport(_mock_handler)
    raw_async = httpx.AsyncClient(
        base_url="https://api.raygust.dev",
        headers={"X-API-Key": "sk_test_secret_key"},
        transport=transport,
    )

    async with AsyncRaygustClient(
        api_key="sk_test_secret_key",
        base_url="https://api.raygust.dev",
        http_client=raw_async,
    ) as client:
        res = await client.chat.send("Async question")
        assert res.answer == "Echo: Async question"
        metrics = await client.metrics.summary("24h")
        assert metrics.total_tokens == 5000
