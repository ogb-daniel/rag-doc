import { AuthenticationError } from "./errors.ts";
import { HttpClient } from "./http.ts";
import type {
  ChatResponse,
  ChatSendOptions,
  ConversationDetail,
  ConversationSummary,
  DashboardStats,
  Document,
  DocumentList,
  GlobalSearchResult,
  HealthResponse,
  MetricsPeriod,
  MetricsSummary,
  PurgeVectorsResponse,
  RaygustClientOptions,
  WorkspaceSettings,
  WorkspaceSettingsUpdate,
} from "./types.ts";

const DEFAULT_BASE_URL = "http://localhost:8000";
const DEFAULT_TIMEOUT_MS = 60_000;

function validateBaseUrl(raw: string): string {
  const cleaned = raw.trim().replace(/\/+$/, "");
  let parsed: URL;
  try {
    parsed = new URL(cleaned);
  } catch {
    throw new Error(`Invalid baseUrl: "${raw}". Expected an http:// or https:// URL.`);
  }
  if (parsed.protocol !== "http:" && parsed.protocol !== "https:") {
    throw new Error(`Invalid baseUrl protocol: "${parsed.protocol}". Expected http: or https:.`);
  }
  return cleaned;
}

function resolveEnvApiKey(): string | undefined {
  const proc = (globalThis as { process?: { env?: Record<string, string | undefined> } }).process;
  return proc?.env?.RAYGUST_API_KEY;
}

class ChatResource {
  private readonly http: HttpClient;

  constructor(http: HttpClient) {
    this.http = http;
  }

  async send(options: ChatSendOptions): Promise<ChatResponse> {
    const payload: Record<string, unknown> = {
      query: options.query,
      use_rag: options.useRag ?? true,
    };
    if (options.conversationId) {
      payload.conversation_id = options.conversationId;
    }
    return this.http.request<ChatResponse>({
      method: "POST",
      path: "/api/v1/chat/",
      body: payload,
    });
  }
}

class ConversationsResource {
  private readonly http: HttpClient;

  constructor(http: HttpClient) {
    this.http = http;
  }

  async list(): Promise<ConversationSummary[]> {
    return this.http.request<ConversationSummary[]>({
      method: "GET",
      path: "/api/v1/conversations/",
    });
  }

  async get(conversationId: string): Promise<ConversationDetail> {
    return this.http.request<ConversationDetail>({
      method: "GET",
      path: `/api/v1/conversations/${encodeURIComponent(conversationId)}`,
    });
  }

  async rename(conversationId: string, title: string): Promise<ConversationSummary> {
    return this.http.request<ConversationSummary>({
      method: "PATCH",
      path: `/api/v1/conversations/${encodeURIComponent(conversationId)}`,
      body: { title },
    });
  }

  async delete(conversationId: string): Promise<void> {
    await this.http.request<void>({
      method: "DELETE",
      path: `/api/v1/conversations/${encodeURIComponent(conversationId)}`,
    });
  }
}

class DocumentsResource {
  private readonly http: HttpClient;

  constructor(http: HttpClient) {
    this.http = http;
  }

  async upload(file: Blob, filename: string): Promise<Document> {
    const formData = new FormData();
    formData.append("file", file, filename);
    return this.http.request<Document>({
      method: "POST",
      path: "/api/v1/documents/upload",
      formData,
    });
  }

  async list(): Promise<DocumentList> {
    return this.http.request<DocumentList>({
      method: "GET",
      path: "/api/v1/documents/",
    });
  }

  async get(documentId: string): Promise<Document> {
    return this.http.request<Document>({
      method: "GET",
      path: `/api/v1/documents/${encodeURIComponent(documentId)}`,
    });
  }

  async delete(documentId: string): Promise<void> {
    await this.http.request<void>({
      method: "DELETE",
      path: `/api/v1/documents/${encodeURIComponent(documentId)}`,
    });
  }

  async purgeVectors(): Promise<PurgeVectorsResponse> {
    return this.http.request<PurgeVectorsResponse>({
      method: "DELETE",
      path: "/api/v1/documents/vectors",
    });
  }
}

class SettingsResource {
  private readonly http: HttpClient;

  constructor(http: HttpClient) {
    this.http = http;
  }

  async get(): Promise<WorkspaceSettings> {
    return this.http.request<WorkspaceSettings>({
      method: "GET",
      path: "/api/v1/settings",
    });
  }

  async update(payload: WorkspaceSettingsUpdate): Promise<WorkspaceSettings> {
    return this.http.request<WorkspaceSettings>({
      method: "PATCH",
      path: "/api/v1/settings",
      body: payload,
    });
  }
}

class MetricsResource {
  private readonly http: HttpClient;

  constructor(http: HttpClient) {
    this.http = http;
  }

  async summary(period: MetricsPeriod = "7d"): Promise<MetricsSummary> {
    return this.http.request<MetricsSummary>({
      method: "GET",
      path: "/api/v1/metrics/summary",
      query: { period },
    });
  }

  async dashboardStats(): Promise<DashboardStats> {
    return this.http.request<DashboardStats>({
      method: "GET",
      path: "/api/v1/dashboard/stats",
    });
  }
}

class SearchResource {
  private readonly http: HttpClient;

  constructor(http: HttpClient) {
    this.http = http;
  }

  async query(q: string, limit = 5): Promise<GlobalSearchResult> {
    return this.http.request<GlobalSearchResult>({
      method: "GET",
      path: "/api/v1/search",
      query: { q, limit },
    });
  }
}

export class RaygustClient {
  readonly baseUrl: string;
  readonly chat: ChatResource;
  readonly conversations: ConversationsResource;
  readonly documents: DocumentsResource;
  readonly settings: SettingsResource;
  readonly metrics: MetricsResource;
  readonly search: SearchResource;
  private readonly http: HttpClient;

  constructor(options: RaygustClientOptions = {}) {
    this.baseUrl = validateBaseUrl(options.baseUrl ?? DEFAULT_BASE_URL);
    const resolvedKey = options.apiKey ?? resolveEnvApiKey();

    const authHeaders: Record<string, string> = {};
    if (resolvedKey) {
      authHeaders["X-API-Key"] = resolvedKey;
    } else if (options.accessToken) {
      authHeaders["Authorization"] = `Bearer ${options.accessToken}`;
    } else {
      throw new AuthenticationError(
        "Missing credentials. Provide apiKey, accessToken, or set RAYGUST_API_KEY.",
      );
    }

    const fetchImpl = options.fetch ?? globalThis.fetch;
    if (typeof fetchImpl !== "function") {
      throw new Error("Global fetch is unavailable; pass a custom fetch implementation.");
    }

    this.http = new HttpClient({
      baseUrl: this.baseUrl,
      authHeaders,
      timeoutMs: options.timeoutMs ?? DEFAULT_TIMEOUT_MS,
      fetchImpl,
    });

    this.chat = new ChatResource(this.http);
    this.conversations = new ConversationsResource(this.http);
    this.documents = new DocumentsResource(this.http);
    this.settings = new SettingsResource(this.http);
    this.metrics = new MetricsResource(this.http);
    this.search = new SearchResource(this.http);
  }

  async health(): Promise<HealthResponse> {
    return this.http.request<HealthResponse>({
      method: "GET",
      path: "/api/v1/health",
    });
  }
}
