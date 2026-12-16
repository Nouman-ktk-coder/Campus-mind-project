import { pino } from 'pino';
import { env } from '../config/env.ts';

/**
 * Structured JSON logs (easy to search in production log tools). In development they are pretty-printed.
 * Secrets in headers are redacted so they never end up in log files.
 */
export const logger = pino({
  level: env.LOG_LEVEL,
  redact: ['req.headers.authorization', 'req.headers.cookie', 'req.headers["x-api-key"]'],
  ...(env.NODE_ENV === 'development'
    ? { transport: { target: 'pino-pretty', options: { colorize: true, translateTime: 'SYS:HH:MM:ss' } } }
    : {}),
});
