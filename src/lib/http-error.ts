/**
 * Throw this from anywhere (routes, services) to send a specific HTTP status:
 *   throw new HttpError(404, 'Document not found');
 * The error handler turns it into a JSON response.
 */
export class HttpError extends Error {
  readonly status: number;
  readonly details?: unknown;

  constructor(status: number, message: string, details?: unknown) {
    super(message);
    this.name = 'HttpError';
    this.status = status;
    this.details = details;
  }
}
