import { Router } from 'express';
import { isChromaUp, isGeminiConfigured } from '../ai/index.ts';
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
 */
healthRouter.get('/ready', async (_req, res) => {
  const chromaUp = await Promise.race([
    isChromaUp(),
    new Promise<boolean>((resolve) => setTimeout(() => resolve(false), 2000)),
  ]);

  const checks = {
    mongo: isMongoConnected() ? 'up' : 'down',
    chroma: chromaUp ? 'up' : 'down',
    gemini: isGeminiConfigured() ? 'configured' : 'missing_api_key',
  };
  const ready = checks.mongo === 'up' && checks.chroma === 'up' && checks.gemini === 'configured';
  res.status(ready ? 200 : 503).json({ status: ready ? 'ready' : 'not_ready', checks });
});
