import assert from "node:assert/strict";
import { describe, it } from "node:test";
import {
  AuthenticationError,
  NotFoundError,
  RateLimitError,
  RaygustClient,
  ServerError,
} from "../src/index.ts";

function createMockFetch(): typeof globalThis.fetch {
  return async (input: string | URL | Request, init?: RequestInit): Promise<Response> => {
    const url = new URL(typeof input === "string" ? input : input.toString());
    const headers = new Headers(init?.headers);
    assert.equal(headers.get("X-API-Key"), "sk_ts_test_key");

    const method = init?.method ?? "GET";

    if (method === "POST" && url.pathname === "/api/v1/chat/") {
      const body = JSON.parse(String(init?.body)) as { query: string; use_rag: boolean };
      return new Response(
        JSON.stringify({
          answer: `Echo: ${body.query}`,
          model_used: "gpt-4o-mini",
          context_injected: body.use_rag,
          conversation_id: "11111111-1111-1111-1111-111111111111",
        }),
        { status: 200, headers: { "Content-Type": "application/json" } },
      );
    }

    if (method === "POST" && url.pathname === "/api/v1/documents/upload") {
      assert.ok(init?.body instanceof FormData);
      return new Response(
        JSON.stringify({
          id: "22222222-2222-2222-2222-222222222222",
          filename: "policy.md",
          content_type: "text/markdown",
          status: "pending",
          chunk_count: 0,
          error_message: null,
          created_at: "2026-12-08T12:00:00Z",
        }),
        { status: 202, headers: { "Content-Type": "application/json" } },
      );
    }

    if (method === "DELETE" && url.pathname === "/api/v1/documents/vectors") {
      return new Response(
        JSON.stringify({ message: "Purged", deleted_documents: 2 }),
        { status: 200, headers: { "Content-Type": "application/json" } },
      );
    }

    if (
      method === "PATCH" &&
      url.pathname === "/api/v1/conversations/11111111-1111-1111-1111-111111111111"
    ) {
      const body = JSON.parse(String(init?.body)) as { title: string };
      return new Response(
        JSON.stringify({
          id: "11111111-1111-1111-1111-111111111111",
          title: body.title,
          created_at: "2026-12-08T12:00:00Z",
          message_count: 2,
        }),
        { status: 200, headers: { "Content-Type": "application/json" } },
      );
    }

    if (method === "PATCH" && url.pathname === "/api/v1/settings") {
      const body = JSON.parse(String(init?.body)) as Record<string, unknown>;
      return new Response(
        JSON.stringify({
          workspace_name: body.workspace_name ?? "Raygust Workspace",
          primary_provider: body.primary_provider ?? "openai",
          temperature: body.temperature ?? 0.2,
          top_k: body.top_k ?? 5,
        }),
        { status: 200, headers: { "Content-Type": "application/json" } },
      );
    }

    if (method === "GET" && url.pathname === "/api/v1/metrics/summary") {
      assert.equal(url.searchParams.get("period"), "30d");
      return new Response(
        JSON.stringify({
          total_calls: 42,
          total_tokens: 12000,
          estimated_cost: 0.05,
          fallback_rate: 4.5,
          llm_requests: [{ time: "Dec 08", openai: 40, anthropic: 2 }],
          token_usage: [{ date: "Dec 08", input_tokens: 8000, output_tokens: 4000 }],
          latency: [{ time: "Dec 08", seconds: 1.3 }],
          cache_ratio: { hits: 30, misses: 12 },
        }),
        { status: 200, headers: { "Content-Type": "application/json" } },
      );
    }

    if (method === "GET" && url.pathname === "/api/v1/search") {
      return new Response(
        JSON.stringify({
          query: url.searchParams.get("q") ?? "",
          documents: [],
          conversations: [],
          api_keys: [],
        }),
        { status: 200, headers: { "Content-Type": "application/json" } },
      );
    }

    if (url.pathname === "/api/v1/documents/rate-limited") {
      return new Response(JSON.stringify({ detail: "Slow down" }), {
        status: 429,
        headers: { "Content-Type": "application/json", "Retry-After": "15" },
      });
    }

    if (url.pathname === "/api/v1/documents/missing") {
      return new Response(JSON.stringify({ detail: "Not found" }), {
        status: 404,
        headers: { "Content-Type": "application/json" },
      });
    }

    if (url.pathname === "/api/v1/documents/boom") {
      return new Response(JSON.stringify({ detail: "Server error" }), {
        status: 500,
        headers: { "Content-Type": "application/json" },
      });
    }

    return new Response(JSON.stringify({ detail: "Unhandled route" }), { status: 404 });
  };
}

describe("RaygustClient", () => {
  it("supports chat, documents, conversations, settings, metrics, and search", async () => {
    const client = new RaygustClient({
      apiKey: "sk_ts_test_key",
      baseUrl: "https://api.raygust.dev",
      fetch: createMockFetch(),
    });

    const chat = await client.chat.send({ query: "What is our SLA?", useRag: true });
    assert.equal(chat.answer, "Echo: What is our SLA?");
    assert.equal(chat.context_injected, true);

    const blob = new Blob(["# Policy\n99.9% uptime"], { type: "text/markdown" });
    const doc = await client.documents.upload(blob, "policy.md");
    assert.equal(doc.filename, "policy.md");

    const purged = await client.documents.purgeVectors();
    assert.equal(purged.deleted_documents, 2);

    const renamed = await client.conversations.rename(chat.conversation_id, "SLA Discussion");
    assert.equal(renamed.title, "SLA Discussion");

    const ws = await client.settings.update({ primary_provider: "anthropic", top_k: 6 });
    assert.equal(ws.primary_provider, "anthropic");
    assert.equal(ws.top_k, 6);

    const metrics = await client.metrics.summary("30d");
    assert.equal(metrics.total_calls, 42);
    assert.equal(metrics.cache_ratio.hits, 30);

    const search = await client.search.query("policy", 10);
    assert.equal(search.query, "policy");
  });

  it("maps HTTP errors to typed exceptions", async () => {
    const client = new RaygustClient({
      apiKey: "sk_ts_test_key",
      baseUrl: "https://api.raygust.dev",
      fetch: createMockFetch(),
    });

    await assert.rejects(
      () => client.documents.get("rate-limited"),
      (err: unknown) => {
        assert.ok(err instanceof RateLimitError);
        assert.equal(err.retryAfter, 15);
        return true;
      },
    );

    await assert.rejects(() => client.documents.get("missing"), NotFoundError);
    await assert.rejects(() => client.documents.get("boom"), ServerError);
  });

  it("throws AuthenticationError when credentials are missing", () => {
    const prev = process.env.RAYGUST_API_KEY;
    delete process.env.RAYGUST_API_KEY;
    try {
      assert.throws(() => new RaygustClient(), AuthenticationError);
    } finally {
      if (prev !== undefined) {
        process.env.RAYGUST_API_KEY = prev;
      }
    }
  });
});
