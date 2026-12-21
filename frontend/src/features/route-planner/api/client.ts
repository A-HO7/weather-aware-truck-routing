/**
 * Thin fetch wrapper for the backend API.
 *
 * The API base defaults to `/api/v1` on the app's own address (Vercel routes it to
 * Django; in development Vite forwards it). Every error becomes an `ApiError` with
 * the backend's `code` and `detail`, and per-field messages for validation errors.
 */

const API_BASE = (import.meta.env.VITE_API_BASE_URL as string | undefined) || '/api/v1';

export type FieldErrors = Record<string, string[]>;

export class ApiError extends Error {
  readonly status: number;
  readonly code: string;
  readonly fieldErrors: FieldErrors;
  /** Seconds to wait before retrying, from the `Retry-After` header. */
  readonly retryAfterSeconds: number | null;

  constructor(
    status: number,
    code: string,
    message: string,
    fieldErrors: FieldErrors = {},
    retryAfterSeconds: number | null = null,
  ) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
    this.code = code;
    this.fieldErrors = fieldErrors;
    this.retryAfterSeconds = retryAfterSeconds;
  }

  /** Worth retrying automatically: network failures and server-side errors, never 4xx. */
  get isTransient(): boolean {
    return this.status === 0 || this.status >= 500;
  }
}

const NETWORK_ERROR = 'Could not reach the server. Check your connection and try again.';

export async function apiRequest<T>(
  path: string,
  init: RequestInit & { json?: unknown } = {},
): Promise<T> {
  const { json, headers, ...rest } = init;
  let response: Response;
  try {
    response = await fetch(`${API_BASE}${path}`, {
      ...rest,
      headers: {
        Accept: 'application/json',
        ...(json === undefined ? {} : { 'Content-Type': 'application/json' }),
        ...headers,
      },
      body: json === undefined ? rest.body : JSON.stringify(json),
    });
  } catch (error) {
    if (error instanceof DOMException && error.name === 'AbortError') throw error;
    throw new ApiError(0, 'network_error', NETWORK_ERROR);
  }

  const body: unknown = await response.json().catch(() => null);
  if (response.ok) return body as T;
  throw toApiError(response, body);
}

function toApiError(response: Response, body: unknown): ApiError {
  const retryAfter = Number(response.headers.get('Retry-After'));
  const retryAfterSeconds = Number.isFinite(retryAfter) && retryAfter > 0 ? retryAfter : null;

  if (isRecord(body) && typeof body.code === 'string' && typeof body.detail === 'string') {
    return new ApiError(response.status, body.code, body.detail, {}, retryAfterSeconds);
  }
  if (response.status === 429) {
    return new ApiError(
      429,
      'throttled',
      'Too many requests. Please wait a moment and try again.',
      {},
      retryAfterSeconds,
    );
  }
  if (response.status === 400 && isRecord(body)) {
    return new ApiError(
      400,
      'invalid_request',
      'Please check the highlighted fields.',
      fieldErrors(body),
    );
  }
  return new ApiError(
    response.status,
    'server_error',
    'Something went wrong on our side. Please try again.',
    {},
    retryAfterSeconds,
  );
}

/** Flattens DRF's validation format, e.g. `{origin: {lat: [...]}}` → `{origin: [...]}`. */
function fieldErrors(body: Record<string, unknown>): FieldErrors {
  const result: FieldErrors = {};
  for (const [field, value] of Object.entries(body)) {
    const messages = collectMessages(value);
    if (messages.length > 0) result[field] = messages;
  }
  return result;
}

function collectMessages(value: unknown): string[] {
  if (typeof value === 'string') return [value];
  if (Array.isArray(value)) return value.flatMap(collectMessages);
  if (isRecord(value)) return Object.values(value).flatMap(collectMessages);
  return [];
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value);
}
