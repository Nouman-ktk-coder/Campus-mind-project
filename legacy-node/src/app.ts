import { randomUUID } from 'node:crypto';
import cors from 'cors';
import express from 'express';
import helmet from 'helmet';
import { pinoHttp } from 'pino-http';
import { env } from './config/env.ts';
import { logger } from './lib/logger.ts';
import { errorHandler, notFound } from './middleware/error-handler.ts';
import { apiRouter } from './routes/index.ts';

const SAFE_REQUEST_ID = /^[\w-]{1,100}$/;

/** Builds the Express app (kept separate from server.ts so tests can use it without opening a port). */
export function createApp() {
  const app = express();
  app.disable('x-powered-by');

  app.use(helmet()); // security headers
  app.use(cors({ origin: env.corsOrigins.length > 0 ? env.corsOrigins : false }));
  app.use(express.json({ limit: '1mb' }));

  // Request logging + a request id on every request (echoed back in the x-request-id header).
  app.use(
    pinoHttp({
      logger,
      genReqId: (req, res) => {
        const incoming = req.headers['x-request-id'];
        const id = typeof incoming === 'string' && SAFE_REQUEST_ID.test(incoming) ? incoming : randomUUID();
        res.setHeader('x-request-id', id);
        return id;
      },
    }),
  );

  app.use('/api', apiRouter);

  app.use(notFound);
  app.use(errorHandler); // must be last
  return app;
}
