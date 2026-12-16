import type { ErrorRequestHandler, RequestHandler } from 'express';
import multer from 'multer';
import { ZodError } from 'zod';
import { HttpError } from '../lib/http-error.ts';

/** Any request that no route handled. */
export const notFound: RequestHandler = (req, _res, next) => {
  next(new HttpError(404, `Route not found: ${req.method} ${req.originalUrl}`));
};

/**
 * One place that turns every error into the same JSON shape:
 *   { "error": { "status": 400, "message": "...", "details": ... }, "requestId": "..." }
 * Unexpected errors are logged with their stack, but the client only sees "Internal server error".
 * Express 5 sends errors thrown in async route handlers here automatically.
 */
export const errorHandler: ErrorRequestHandler = (err, req, res, _next) => {
  let status = 500;
  let message = 'Internal server error';
  let details: unknown;

  if (err instanceof HttpError) {
    ({ status, message, details } = err);
  } else if (err instanceof ZodError) {
    status = 400;
    message = 'Validation failed';
    details = err.issues.map((issue) => ({ path: issue.path.join('.'), message: issue.message }));
  } else if (err instanceof multer.MulterError) {
    status = err.code === 'LIMIT_FILE_SIZE' ? 413 : 400;
    message = err.code === 'LIMIT_FILE_SIZE' ? 'The file is too large' : `Upload error: ${err.message}`;
  } else if (typeof err?.status === 'number' && err.status < 500 && err.expose) {
    // errors from Express itself, e.g. malformed JSON body (400) or body too large (413)
    status = err.status;
    message = err.message;
  }

  if (status >= 500) req.log.error({ err }, 'Unhandled error');

  res.status(status).json({
    error: { status, message, ...(details === undefined ? {} : { details }) },
    requestId: req.id,
  });
};
