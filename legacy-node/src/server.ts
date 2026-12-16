import type { Server } from 'node:http';
import { createApp } from './app.ts';
import { env } from './config/env.ts';
import { logger } from './lib/logger.ts';
import { connectMongo, disconnectMongo } from './lib/mongo.ts';
import { resumePendingIngestion } from './services/ingestion/ingestion.queue.ts';

let server: Server | undefined;

async function start(): Promise<void> {
  await connectMongo(); // no database = no API: fail at startup, not on the first request

  server = createApp().listen(env.PORT, () => {
    logger.info(`DocuMind API running on http://localhost:${env.PORT}/api (${env.NODE_ENV})`);
  });

  await resumePendingIngestion(); // finish documents interrupted by the last shutdown
}

/** Stop accepting requests, finish in-flight ones, then close the database (Ctrl+C / container stop). */
function shutdown(signal: string): void {
  logger.info(`${signal} received, shutting down`);
  setTimeout(() => process.exit(1), 10_000).unref(); // force exit if something hangs

  const closeDatabase = () =>
    disconnectMongo()
      .catch((err: unknown) => logger.error({ err }, 'Error closing MongoDB'))
      .finally(() => process.exit(0));

  if (server) server.close(() => void closeDatabase());
  else void closeDatabase();
}

process.on('SIGINT', () => shutdown('SIGINT'));
process.on('SIGTERM', () => shutdown('SIGTERM'));
process.on('unhandledRejection', (reason) => {
  logger.fatal({ reason }, 'Unhandled promise rejection');
  process.exit(1);
});

start().catch((err: unknown) => {
  logger.fatal({ err }, 'Failed to start. Is MongoDB running at MONGODB_URI?');
  process.exit(1);
});
