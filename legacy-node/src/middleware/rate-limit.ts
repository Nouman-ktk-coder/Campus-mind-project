import { rateLimit } from 'express-rate-limit';
import { HttpError } from '../lib/http-error.ts';

/** Limits per IP. Each chat question costs real tokens, so it gets the tightest limit. */
const limiter = (limit: number, what: string) =>
  rateLimit({
    windowMs: 60_000,
    limit,
    standardHeaders: 'draft-7',
    legacyHeaders: false,
    handler: (_req, _res, next) => next(new HttpError(429, `Too many ${what}. Please wait a minute and try again.`)),
  });

export const chatLimiter = limiter(20, 'questions');
export const uploadLimiter = limiter(30, 'uploads');
