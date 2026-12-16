import { logger } from '../../lib/logger.ts';
import { DocumentModel } from '../../models/document.model.ts';
import { processDocument } from './ingestion.service.ts';

/**
 * A tiny in-process queue: documents are processed one at a time, in upload order. One at a time keeps us
 * well inside the Gemini rate limits. (At larger scale this becomes a real job queue such as BullMQ + Redis,
 * so work survives restarts and can run on separate worker machines.)
 */
const queued = new Set<string>();
let tail: Promise<void> = Promise.resolve();

export function enqueueIngestion(documentId: string): void {
  if (queued.has(documentId)) return;
  queued.add(documentId);

  tail = tail
    .then(() => processDocument(documentId))
    .catch((error: unknown) => logger.error({ err: error, documentId }, 'Unexpected ingestion error'))
    .finally(() => queued.delete(documentId));
}

/** On startup, pick up documents that were waiting or interrupted when the server last stopped. */
export async function resumePendingIngestion(): Promise<void> {
  const pending = await DocumentModel.find({ status: { $in: ['uploaded', 'processing'] } })
    .sort({ createdAt: 1 })
    .select('_id')
    .lean();
  for (const doc of pending) enqueueIngestion(doc._id.toString());
  if (pending.length > 0) logger.info(`Resuming ingestion of ${pending.length} document(s)`);
}
