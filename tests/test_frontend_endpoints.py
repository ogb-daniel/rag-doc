import os
from collections.abc import AsyncGenerator
from datetime import datetime, timedelta, timezone
from typing import Any
from unittest.mock import AsyncMock, patch
from urllib.parse import parse_qs, urlparse

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy import create_engine, event
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from src.api.v1.api import api_router
from src.core.config import settings
from src.core.database import Base, get_db
from src.core.redis_store import auth_state_store
from src.models.usage import LLMUsageLog
from src.services.llm.base import ChatResponse


@compiles(ARRAY, "sqlite")
def _compile_pg_array_for_sqlite(_type: Any, _compiler: Any, **_kw: Any) -> str:
    return "JSON"


class InMemoryAsyncRedis:
    """Deterministic in-memory async Redis stub for offline integration tests."""

    def __init__(self) -> None:
        self.data: dict[str, str] = {}

    async def get(self, key: str) -> str | None:
        return self.data.get(key)

    async def mget(self, keys: list[str]) -> list[str | None]:
        return [self.data.get(k) for k in keys]

    async def set(
        self,
        key: str,
        value: str,
        ex: int | None = None,
        nx: bool = False,
    ) -> bool:
        _ = ex
        if nx and key in self.data:
            return False
        self.data[key] = str(value)
        return True

    async def incr(self, key: str) -> int:
        next_val = int(self.data.get(key, "0")) + 1
        self.data[key] = str(next_val)
        return next_val

    async def expire(self, key: str, seconds: int) -> bool:
        _ = (key, seconds)
        return True

    async def delete(self, *keys: str) -> int:
        removed = 0
        for k in keys:
            if k in self.data:
                del self.data[k]
                removed += 1
        return removed


class AsyncSessionAdapter:
    """Thin async wrapper around a synchronous SQLite SQLAlchemy Session."""

    def __init__(self, sync_session: Session) -> None:
        self._s = sync_session

    def add(self, instance: Any) -> None:
        self._s.add(instance)

    async def execute(self, statement: Any, *args: Any, **kwargs: Any) -> Any:
        return self._s.execute(statement, *args, **kwargs)

    async def commit(self) -> None:
        self._s.commit()

    async def rollback(self) -> None:
        self._s.rollback()

    async def refresh(self, instance: Any) -> None:
        self._s.refresh(instance)

    async def delete(self, instance: Any) -> None:
        self._s.delete(instance)

    def close(self) -> None:
        self._s.close()


@pytest.fixture()
def test_env(tmp_path: Any) -> Any:
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )

    @event.listens_for(engine, "connect")
    def _enable_sqlite_fk(dbapi_connection: Any, _connection_record: Any) -> None:
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    # Patch array default to list on SQLite for APIKey creation
    Base.metadata.create_all(bind=engine)
    session_factory = sessionmaker(bind=engine, expire_on_commit=False)

    fake_redis = InMemoryAsyncRedis()
    auth_state_store.set_client(fake_redis)

    upload_dir = tmp_path / "uploads"
    upload_dir.mkdir(parents=True, exist_ok=True)
    orig_upload_dir = settings.UPLOAD_DIR
    settings.UPLOAD_DIR = str(upload_dir)

    test_app = FastAPI(openapi_url="/api/openapi.json")
    test_app.include_router(api_router)

    async def _override_get_db() -> AsyncGenerator[AsyncSessionAdapter, None]:
        sync_session = session_factory()
        adapter = AsyncSessionAdapter(sync_session)
        try:
            yield adapter
        finally:
            adapter.close()

    test_app.dependency_overrides[get_db] = _override_get_db

    yield {
        "app": test_app,
        "session_factory": session_factory,
        "redis": fake_redis,
        "upload_dir": upload_dir,
    }

    settings.UPLOAD_DIR = orig_upload_dir
    Base.metadata.drop_all(bind=engine)
    engine.dispose()


async def _register_and_login(
    client: httpx.AsyncClient,
    email: str = "alice@example.com",
    password: str = "StrongPass123!",
) -> tuple[dict[str, Any], str]:
    reg = await client.post("/api/v1/auth/register", json={"email": email, "password": password})
    assert reg.status_code == 201, reg.text
    login = await client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert login.status_code == 200, login.text
    token = login.json()["access_token"]
    return reg.json(), token


@pytest.mark.asyncio
async def test_settings_profile_and_chat_defaults(test_env: Any) -> None:
    transport = httpx.ASGITransport(app=test_env["app"])
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
        _, token = await _register_and_login(client)
        headers = {"Authorization": f"Bearer {token}"}

        # 1. Default workspace settings
        res = await client.get("/api/v1/settings", headers=headers)
        assert res.status_code == 200
        assert res.json() == {
            "workspace_name": "Raygust Workspace",
            "primary_provider": "openai",
            "temperature": 0.2,
            "top_k": 5,
        }

        # Update workspace settings to Anthropic + custom temperature/top_k
        patch_res = await client.patch(
            "/api/v1/settings",
            headers=headers,
            json={
                "workspace_name": "Acme AI Lab",
                "primary_provider": "anthropic",
                "temperature": 0.45,
                "top_k": 8,
            },
        )
        assert patch_res.status_code == 200
        assert patch_res.json()["primary_provider"] == "anthropic"
        assert patch_res.json()["top_k"] == 8

        # 2. Account profile display_name update
        me_patch = await client.patch(
            "/api/v1/users/me",
            headers=headers,
            json={"display_name": "Alice Mercer"},
        )
        assert me_patch.status_code == 200
        assert me_patch.json()["display_name"] == "Alice Mercer"
        assert me_patch.json()["role"] == "Workspace Owner"

        # Verify /api/v1/chat/ uses saved settings (top_k=8, temperature=0.45, primary_provider=anthropic)
        with (
            patch(
                "src.api.v1.chat.retrieval_service.retrieve_context",
                new=AsyncMock(return_value="Refunds within 30 days."),
            ) as mock_retrieve,
            patch(
                "src.services.llm.router.llm_router.anthropic.generate_response",
                new=AsyncMock(
                    return_value=ChatResponse(
                        content="30-day refund window.",
                        model_used="claude-3-haiku-20240307",
                        input_tokens=120,
                        output_tokens=40,
                    )
                ),
            ) as mock_anthropic,
        ):
            chat_res = await client.post(
                "/api/v1/chat/",
                headers=headers,
                json={"query": "What is our refund policy?", "use_rag": True},
            )
            assert chat_res.status_code == 200, chat_res.text
            body = chat_res.json()
            assert body["model_used"] == "claude-3-haiku-20240307"
            assert body["context_injected"] is True
            mock_retrieve.assert_awaited_once()
            assert mock_retrieve.await_args is not None
            assert mock_retrieve.await_args.kwargs["top_k"] == 8
            mock_anthropic.assert_awaited_once()
            assert mock_anthropic.await_args is not None
            assert mock_anthropic.await_args.kwargs["temperature"] == 0.45

            conv_id = body["conversation_id"]

        # 11. Rename conversation
        rename_res = await client.patch(
            f"/api/v1/conversations/{conv_id}",
            headers=headers,
            json={"title": "Refund Policy Q&A"},
        )
        assert rename_res.status_code == 200
        assert rename_res.json()["title"] == "Refund Policy Q&A"
        assert rename_res.json()["message_count"] == 2


@pytest.mark.asyncio
async def test_email_otp_password_flows_and_logout_revocation(test_env: Any) -> None:
    captured_otps: list[str] = []
    captured_resets: list[str] = []

    async def _capture_otp(_email: str, code: str) -> bool:
        captured_otps.append(code)
        return True

    async def _capture_reset(_email: str, raw_token: str) -> bool:
        captured_resets.append(raw_token)
        return True

    transport = httpx.ASGITransport(app=test_env["app"])
    with (
        patch("src.api.v1.auth.email_service.send_verification_otp", side_effect=_capture_otp),
        patch("src.api.v1.auth.email_service.send_password_reset", side_effect=_capture_reset),
    ):
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            user_data, token = await _register_and_login(client, email="bob@example.com")
            assert user_data["is_email_verified"] is False
            assert len(captured_otps) == 1

            # 7. Verify email with wrong OTP then correct OTP
            bad_verify = await client.post(
                "/api/v1/auth/verify-email",
                json={"email": "bob@example.com", "code": "000000"},
            )
            if captured_otps[0] != "000000":
                assert bad_verify.status_code == 400

            good_verify = await client.post(
                "/api/v1/auth/verify-email",
                json={"email": "bob@example.com", "code": captured_otps[0]},
            )
            assert good_verify.status_code == 200
            assert good_verify.json()["verified"] is True

            me = await client.get("/api/v1/users/me", headers={"Authorization": f"Bearer {token}"})
            assert me.json()["is_email_verified"] is True

            # 3. Change password invalidates old token and returns fresh token
            wrong_pw = await client.post(
                "/api/v1/auth/change-password",
                headers={"Authorization": f"Bearer {token}"},
                json={"current_password": "WrongPassword!", "new_password": "NewStrongPass456!"},
            )
            assert wrong_pw.status_code == 400

            chg_pw = await client.post(
                "/api/v1/auth/change-password",
                headers={"Authorization": f"Bearer {token}"},
                json={"current_password": "StrongPass123!", "new_password": "NewStrongPass456!"},
            )
            assert chg_pw.status_code == 200
            rotated_token = chg_pw.json()["access_token"]

            old_me = await client.get("/api/v1/users/me", headers={"Authorization": f"Bearer {token}"})
            assert old_me.status_code == 401

            new_me = await client.get("/api/v1/users/me", headers={"Authorization": f"Bearer {rotated_token}"})
            assert new_me.status_code == 200

            # 9. Forgot / Reset password
            forgot = await client.post("/api/v1/auth/forgot-password", json={"email": "bob@example.com"})
            assert forgot.status_code == 200
            assert len(captured_resets) == 1

            reset = await client.post(
                "/api/v1/auth/reset-password",
                json={"token": captured_resets[0], "new_password": "ResetPassword789!"},
            )
            assert reset.status_code == 200

            # Old rotated token must now fail due to token_version increment
            after_reset = await client.get("/api/v1/users/me", headers={"Authorization": f"Bearer {rotated_token}"})
            assert after_reset.status_code == 401

            # Login with reset password and test 10. Server-side logout revocation
            relogin = await client.post(
                "/api/v1/auth/login",
                json={"email": "bob@example.com", "password": "ResetPassword789!"},
            )
            assert relogin.status_code == 200
            fresh_jwt = relogin.json()["access_token"]

            logout_res = await client.post(
                "/api/v1/auth/logout",
                headers={"Authorization": f"Bearer {fresh_jwt}"},
            )
            assert logout_res.status_code == 200

            post_logout = await client.get("/api/v1/users/me", headers={"Authorization": f"Bearer {fresh_jwt}"})
            assert post_logout.status_code == 401


@pytest.mark.asyncio
async def test_google_oauth_flow(test_env: Any) -> None:
    orig_id, orig_secret = settings.GOOGLE_CLIENT_ID, settings.GOOGLE_CLIENT_SECRET
    settings.GOOGLE_CLIENT_ID = "google-client-id.apps.googleusercontent.com"
    settings.GOOGLE_CLIENT_SECRET = "google-client-secret"

    try:
        transport = httpx.ASGITransport(app=test_env["app"])
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            # Apple returns 501 since only Google is enabled
            apple_res = await client.get("/api/v1/auth/oauth/apple")
            assert apple_res.status_code == 501

            # Disallowed external redirect_to blocked (Open Redirect protection)
            evil_res = await client.get(
                "/api/v1/auth/oauth/google",
                params={"redirect_to": "https://evil.example.com/steal"},
            )
            assert evil_res.status_code == 400

            # Valid Google authorize redirect
            auth_res = await client.get("/api/v1/auth/oauth/google")
            assert auth_res.status_code == 302
            loc = auth_res.headers["location"]
            parsed = urlparse(loc)
            state = parse_qs(parsed.query)["state"][0]

            mock_profile = {
                "sub": "google-uid-999",
                "email": "oauth.user@example.com",
                "email_verified": True,
                "name": "OAuth User",
            }

            with patch(
                "src.api.v1.auth._fetch_google_oauth_profile",
                new=AsyncMock(return_value=mock_profile),
            ):
                cb_res = await client.get(
                    "/api/v1/auth/oauth/google/callback",
                    params={"code": "4/mock-google-auth-code", "state": state},
                )
                assert cb_res.status_code == 302
                cb_loc = cb_res.headers["location"]
                # Verify raw JWT is NOT leaked in URL query string
                assert "eyJ" not in cb_loc
                oauth_code = parse_qs(urlparse(cb_loc).query)["oauth_code"][0]

            ex_res = await client.post("/api/v1/auth/oauth/exchange", json={"code": oauth_code})
            assert ex_res.status_code == 200
            jwt_token = ex_res.json()["access_token"]

            me = await client.get("/api/v1/users/me", headers={"Authorization": f"Bearer {jwt_token}"})
            assert me.status_code == 200
            assert me.json()["email"] == "oauth.user@example.com"
            assert me.json()["display_name"] == "OAuth User"
            assert me.json()["is_email_verified"] is True
    finally:
        settings.GOOGLE_CLIENT_ID = orig_id
        settings.GOOGLE_CLIENT_SECRET = orig_secret


@pytest.mark.asyncio
async def test_invites_search_metrics_purge_newsletter_and_delete_account(test_env: Any) -> None:
    transport = httpx.ASGITransport(app=test_env["app"])
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
        user_info, token = await _register_and_login(client, email="owner@example.com")
        headers = {"Authorization": f"Bearer {token}"}

        # 8. Team invitations
        with patch("src.api.v1.workspaces.email_service.send_workspace_invite", new=AsyncMock(return_value=True)):
            inv_res = await client.post(
                "/api/v1/workspaces/invites",
                headers=headers,
                json={"emails": ["teammate1@example.com", "teammate2@example.com", "teammate1@example.com"]},
            )
            assert inv_res.status_code == 201
            assert inv_res.json()["count"] == 2

        # Upload a document + create a conversation + seed usage logs
        with patch("src.api.v1.documents.process_document_task.delay") as mock_delay:
            up_res = await client.post(
                "/api/v1/documents/upload",
                headers=headers,
                files={"file": ("architecture_spec.md", b"# System Architecture\nRAG pipeline", "text/markdown")},
            )
            assert up_res.status_code == 202, up_res.text
            mock_delay.assert_called_once()
            saved_files = os.listdir(test_env["upload_dir"])
            assert len(saved_files) == 1

        # Seed LLM usage logs and cache stats for Metrics (#13)
        now = datetime.now(timezone.utc)
        with test_env["session_factory"]() as sync_db:
            import uuid as _uuid

            uid = _uuid.UUID(user_info["id"])
            sync_db.add_all(
                [
                    LLMUsageLog(
                        user_id=uid,
                        provider="openai",
                        model_used="gpt-4o-mini",
                        input_tokens=1000,
                        output_tokens=500,
                        latency_seconds=1.2,
                        is_fallback=False,
                        created_at=now - timedelta(hours=2),
                    ),
                    LLMUsageLog(
                        user_id=uid,
                        provider="anthropic",
                        model_used="claude-3-haiku-20240307",
                        input_tokens=2000,
                        output_tokens=800,
                        latency_seconds=1.8,
                        is_fallback=True,
                        created_at=now - timedelta(hours=1),
                    ),
                ]
            )
            sync_db.commit()

        await auth_state_store.record_cache_event(user_info["id"], hit=True)
        await auth_state_store.record_cache_event(user_info["id"], hit=True)
        await auth_state_store.record_cache_event(user_info["id"], hit=False)

        # 13. Metrics summary across 24h / 7d / 30d
        for period, expected_len in [("24h", 24), ("7d", 7), ("30d", 30)]:
            m_res = await client.get(f"/api/v1/metrics/summary?period={period}", headers=headers)
            assert m_res.status_code == 200, m_res.text
            m_body = m_res.json()
            assert m_body["total_calls"] == 2
            assert m_body["total_tokens"] == 4300
            assert m_body["fallback_rate"] == 50.0
            assert len(m_body["llm_requests"]) == expected_len
            assert len(m_body["token_usage"]) == expected_len
            assert len(m_body["latency"]) == expected_len
            assert m_body["cache_ratio"] == {"hits": 2, "misses": 1}

        # Dashboard stats reflects monthly tokens
        stats_res = await client.get("/api/v1/dashboard/stats", headers=headers)
        assert stats_res.status_code == 200
        assert stats_res.json()["tokens_used_month"] == 4300

        # 12. Global search (including wildcard escaping safety)
        search_res = await client.get("/api/v1/search?q=architecture", headers=headers)
        assert search_res.status_code == 200
        assert len(search_res.json()["documents"]) == 1
        assert search_res.json()["documents"][0]["filename"] == "architecture_spec.md"

        wildcard_res = await client.get("/api/v1/search?q=%25", headers=headers)
        assert wildcard_res.status_code == 200
        assert len(wildcard_res.json()["documents"]) == 0

        # 4. Purge all vector data & documents
        with patch("src.api.v1.documents.qdrant_service.delete_by_user_id") as mock_purge_qdrant:
            purge_res = await client.delete("/api/v1/documents/vectors", headers=headers)
            assert purge_res.status_code == 200
            assert purge_res.json()["deleted_documents"] == 1
            mock_purge_qdrant.assert_called_once()
            assert os.listdir(test_env["upload_dir"]) == []

        # 14. Footer newsletter subscription (idempotent upsert)
        news1 = await client.post(
            "/api/v1/newsletter/subscribe",
            json={"name": "Jane Dev", "email": "jane@example.com"},
        )
        assert news1.status_code == 201
        news2 = await client.post(
            "/api/v1/newsletter/subscribe",
            json={"name": "Jane Developer", "email": "jane@example.com"},
        )
        assert news2.status_code == 201
        assert news2.json()["subscribed"] is True

        # 13b. Verify OpenAPI schema exposes typed MetricsSummaryResponse & period query enum
        openapi_res = await client.get("/api/openapi.json")
        assert openapi_res.status_code == 200
        spec = openapi_res.json()
        metrics_op = spec["paths"]["/api/v1/metrics/summary"]["get"]
        assert any(p["name"] == "period" for p in metrics_op["parameters"])
        assert "MetricsSummaryResponse" in spec["components"]["schemas"]

        # 5. Delete account & workspace cascades and revokes token
        with patch("src.api.v1.users.qdrant_service.delete_by_user_id") as mock_del_qdrant:
            del_res = await client.delete("/api/v1/users/me", headers=headers)
            assert del_res.status_code == 204
            mock_del_qdrant.assert_called_once()

        after_del = await client.get("/api/v1/users/me", headers=headers)
        assert after_del.status_code == 401
