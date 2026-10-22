/**
 * Small fetch wrapper for the DocuMind API. Calls go to /api/... on the same origin; in development Vite
 * proxies them to the Express backend (see vite.config.ts).
 */
export class ApiError extends Error {
  readonly status: number;
  readonly requestId?: string;
  readonly details?: unknown;

  constructor(status: number, message: string, requestId?: string, details?: unknown) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
    this.requestId = requestId;
    this.details = details;
  }
}

interface ErrorBody {
  error?: { status?: number; message?: string; details?: unknown };
  requestId?: string;
}

export async function apiRequest<T>(path: string, init: RequestInit = {}): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`/api${path}`, {
      ...init,
      headers: { Accept: 'application/json', ...init.headers },
    });
  } catch {
    throw new ApiError(0, 'Cannot reach the API. Is the backend running (npm run dev in the project root)?');
  }

  const text = await response.text();
  const body: unknown = text ? safeJson(text) : null;

  if (!response.ok) {
    const error = (body as ErrorBody | null) ?? {};
    throw new ApiError(
      response.status,
      error.error?.message ?? (response.status === 502 || response.status === 504
        ? 'The backend is not running'
        : response.statusText),
      error.requestId,
      error.error?.details,
    );
  }
  return body as T;
}

function safeJson(text: string): unknown {
  try {
    return JSON.parse(text);
  } catch {
    return { error: { message: text.slice(0, 200) } };
  }
}

export const isNotImplemented = (error: unknown) => error instanceof ApiError && error.status === 404;
