import { HttpError } from '../../lib/http-error.ts';
import { logger } from '../../lib/logger.ts';

/** HTTP statuses worth retrying: timeouts, rate limits (429) and temporary server errors. */
const RETRYABLE_STATUS = new Set([408, 429, 500, 502, 503, 504]);
const RETRYABLE_CODES = new Set(['ECONNRESET', 'ETIMEDOUT', 'ECONNREFUSED', 'EAI_AGAIN']);

export function isRetryable(error: unknown): boolean {
  if (error instanceof HttpError) return false; // our own errors (e.g. missing API key) won't fix themselves
  const { status, code } = (error ?? {}) as { status?: unknown; code?: unknown };
  if (typeof status === 'number') return RETRYABLE_STATUS.has(status);
  return typeof code === 'string' && RETRYABLE_CODES.has(code);
}

export interface RetryOptions {
  attempts?: number;
  baseDelayMs?: number;
  label?: string;
}

/**
 * Runs fn, retrying transient failures with exponential backoff + jitter (500ms, ~1s, ~2s...).
 * Permanent errors (bad request, invalid key) are thrown immediately - retrying them only wastes quota.
 */
export async function withRetry<T>(fn: () => Promise<T>, options: RetryOptions = {}): Promise<T> {
  const { attempts = 3, baseDelayMs = 500, label = 'operation' } = options;
  let lastError: unknown;

  for (let attempt = 1; attempt <= attempts; attempt++) {
    try {
      return await fn();
    } catch (error) {
      lastError = error;
      if (attempt === attempts || !isRetryable(error)) break;
      const delayMs = Math.round(baseDelayMs * 2 ** (attempt - 1) * (0.5 + Math.random()));
      logger.warn({ label, attempt, delayMs }, 'Transient error, retrying');
      await new Promise((resolve) => setTimeout(resolve, delayMs));
    }
  }
  throw lastError;
}
