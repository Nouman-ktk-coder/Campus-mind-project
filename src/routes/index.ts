import { Router } from 'express';
import { healthRouter } from './health.routes.ts';

/** All API routes, mounted under /api in app.ts. New feature routers get added here. */
export const apiRouter = Router();

apiRouter.use('/health', healthRouter);
// Next steps:
// apiRouter.use('/documents', documentsRouter);   upload, list, delete documents
// apiRouter.use('/chat', chatRouter);             ask questions over the documents
