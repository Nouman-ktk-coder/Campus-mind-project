import { Router } from 'express';
import { isMongoConnected } from '../lib/mongo.ts';

export const healthRouter = Router();

/** GET /api/health - liveness: the process is up (cheap, no dependency checks). */
healthRouter.get('/', (_req, res) => {
  res.json({
    status: 'ok',
    uptimeSeconds: Math.round(process.uptime()),
    timestamp: new Date().toISOString(),
  });
});

/**
 * GET /api/health/ready - readiness: can we actually serve requests? Checks dependencies.
 * Returns 503 when something is down, so a load balancer stops sending traffic here.
 * (Chroma and Gemini checks get added in step 4.)
 */
healthRouter.get('/ready', (_req, res) => {
  const checks = { mongo: isMongoConnected() ? 'up' : 'down' };
  const ready = Object.values(checks).every((state) => state === 'up');
  res.status(ready ? 200 : 503).json({ status: ready ? 'ready' : 'not_ready', checks });
});
