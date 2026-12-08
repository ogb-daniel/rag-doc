import {
  AuthenticationError,
  ForbiddenError,
  NetworkError,
  NotFoundError,
  RateLimitError,
  RaygustError,
  ServerError,
  ValidationError,
} from "./errors.ts";

export interface HttpRequestOptions {
  method: "GET" | "POST" | "PATCH" | "DELETE";
  path: string;
  query?: Record<string, string | number | undefined>;
  body?: unknown;
  formData?: FormData;
}

export class HttpClient {
  readonly baseUrl: string;
  private readonly authHeaders: Record<string, string>;
  private readonly timeoutMs: number;
  private readonly fetchImpl: typeof globalThis.fetch;

  constructor(params: {
    baseUrl: string;
    authHeaders: Record<string, string>;
    timeoutMs: number;
    fetchImpl: typeof globalThis.fetch;
  }) {
    this.baseUrl = params.baseUrl;
    this.authHeaders = params.authHeaders;
    this.timeoutMs = params.timeoutMs;
    this.fetchImpl = params.fetchImpl;
  }

  async request<T>(options: HttpRequestOptions): Promise<T> {
    const url = new URL(`${this.baseUrl}${options.path}`);
    if (options.query) {
      for (const [k, v] of Object.entries(options.query)) {
        if (v !== undefined) {
          url.searchParams.set(k, String(v));
        }
      }
    }

    const headers: Record<string, string> = {
      Accept: "application/json",
      ...this.authHeaders,
    };

    let body: BodyInit | undefined;
    if (options.formData) {
      body = options.formData;
    } else if (options.body !== undefined) {
      headers["Content-Type"] = "application/json";
      body = JSON.stringify(options.body);
    }

    let response: Response;
    try {
      response = await this.fetchImpl(url.toString(), {
        method: options.method,
        headers,
        body,
        signal: AbortSignal.timeout(this.timeoutMs),
      });
    } catch (err: unknown) {
      const msg = err instanceof Error ? err.message : String(err);
      throw new NetworkError(`Request to Raygust API failed: ${msg}`);
    }

    if (!response.ok) {
      await this.throwForStatus(response);
    }

    if (response.status === 204) {
      return undefined as unknown as T;
    }

    return (await response.json()) as T;
  }

  private async throwForStatus(response: Response): Promise<never> {
    let detail: unknown = undefined;
    let message = `Raygust API error (HTTP ${response.status})`;

    try {
      const data = (await response.json()) as Record<string, unknown>;
      detail = data.detail ?? data;
      if (typeof data.detail === "string") {
        message = data.detail;
      }
    } catch {
      detail = response.statusText;
    }

    const statusCode = response.status;
    if (statusCode === 401) {
      throw new AuthenticationError(message, { statusCode, detail });
    }
    if (statusCode === 403) {
      throw new ForbiddenError(message, { statusCode, detail });
    }
    if (statusCode === 404) {
      throw new NotFoundError(message, { statusCode, detail });
    }
    if (statusCode === 400 || statusCode === 422) {
      throw new ValidationError(message, { statusCode, detail });
    }
    if (statusCode === 429) {
      const rawRetry = response.headers.get("Retry-After");
      const parsed = rawRetry ? Number(rawRetry) : NaN;
      throw new RateLimitError(message, {
        statusCode,
        detail,
        retryAfter: Number.isFinite(parsed) ? parsed : undefined,
      });
    }
    if (statusCode >= 500) {
      throw new ServerError(message, { statusCode, detail });
    }
    throw new RaygustError(message, { statusCode, detail });
  }
}
