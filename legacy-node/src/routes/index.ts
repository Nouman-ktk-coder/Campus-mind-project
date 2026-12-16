import { Router } from 'express';
import { chatRouter } from './chat.routes.ts';
import { documentsRouter } from './documents.routes.ts';
import { healthRouter } from './health.routes.ts';

/** All API routes, mounted under /api in app.ts. */
export const apiRouter = Router();

apiRouter.use('/health', healthRouter);
apiRouter.use('/documents', documentsRouter); // upload, list, inspect chunks, reprocess, delete
apiRouter.use('/chat', chatRouter); // ask questions over the documents
