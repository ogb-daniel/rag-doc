export interface RaygustErrorOptions {
  statusCode?: number;
  detail?: unknown;
}

export class RaygustError extends Error {
  readonly statusCode?: number;
  readonly detail?: unknown;

  constructor(message: string, options: RaygustErrorOptions = {}) {
    super(message);
    this.name = "RaygustError";
    this.statusCode = options.statusCode;
    this.detail = options.detail;
  }
}

export class AuthenticationError extends RaygustError {
  constructor(message: string, options: RaygustErrorOptions = {}) {
    super(message, { statusCode: 401, ...options });
    this.name = "AuthenticationError";
  }
}

export class ForbiddenError extends RaygustError {
  constructor(message: string, options: RaygustErrorOptions = {}) {
    super(message, { statusCode: 403, ...options });
    this.name = "ForbiddenError";
  }
}

export class NotFoundError extends RaygustError {
  constructor(message: string, options: RaygustErrorOptions = {}) {
    super(message, { statusCode: 404, ...options });
    this.name = "NotFoundError";
  }
}

export class ValidationError extends RaygustError {
  constructor(message: string, options: RaygustErrorOptions = {}) {
    super(message, { statusCode: 422, ...options });
    this.name = "ValidationError";
  }
}

export class RateLimitError extends RaygustError {
  readonly retryAfter?: number;

  constructor(
    message: string,
    options: RaygustErrorOptions & { retryAfter?: number } = {},
  ) {
    super(message, { statusCode: 429, ...options });
    this.name = "RateLimitError";
    this.retryAfter = options.retryAfter;
  }
}

export class ServerError extends RaygustError {
  constructor(message: string, options: RaygustErrorOptions = {}) {
    super(message, { statusCode: 500, ...options });
    this.name = "ServerError";
  }
}

export class NetworkError extends RaygustError {
  constructor(message: string, options: RaygustErrorOptions = {}) {
    super(message, options);
    this.name = "NetworkError";
  }
}
