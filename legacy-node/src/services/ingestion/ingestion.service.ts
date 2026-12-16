import { chunkSections, embedDocuments, deleteDocumentVectors, upsertChunks } from '../../ai/index.ts';
import { env } from '../../config/env.ts';
import { readStoredFile } from '../../lib/file-storage.ts';
import { logger } from '../../lib/logger.ts';
import { ChunkModel } from '../../models/chunk.model.ts';
import { DocumentModel } from '../../models/document.model.ts';
import { extractText } from './text-extractor.ts';

/**
 * The ingestion pipeline for one document:
 *
 *   file on disk -> extract text (per page) -> chunk (LangChain) -> save chunks (MongoDB)
 *                -> embed chunks (Gemini) -> store vectors (Chroma) -> status "ready"
 *
 * Safe to run again for the same document: old chunks and vectors are removed first.
 */
export async function processDocument(documentId: string): Promise<void> {
  const document = await DocumentModel.findById(documentId);
  if (!document) return; // deleted while waiting in the queue

  const started = Date.now();
  const log = logger.child({ documentId, title: document.title });
  document.status = 'processing';
  document.error = null;
  await document.save();

  try {
    // 1. Extract
    const file = await readStoredFile(document.storagePath);
    const { sections, pageCount } = await extractText(file, document.mimeType);

    // 2. Chunk
    const chunks = await chunkSections(sections);
    if (chunks.length === 0) {
      throw new Error('No readable text found. Scanned PDFs (images of text) need OCR, which is not supported yet.');
    }

    // 3. Replace any previous chunks/vectors (re-processing)
    await deleteDocumentVectors(documentId);
    await ChunkModel.deleteMany({ documentId: document._id });
    const saved = await ChunkModel.insertMany(
      chunks.map((chunk) => ({
        documentId: document._id,
        chunkIndex: chunk.chunkIndex,
        text: chunk.text,
        pageNumber: chunk.pageNumber,
        tokenEstimate: chunk.tokenEstimate,
        contentHash: chunk.contentHash,
      })),
    );

    // 4. Embed (the title is extra context for gemini-embedding-2)
    const vectors = await embedDocuments(chunks.map((chunk) => ({ text: chunk.text, title: document.title })));

    // 5. Index in Chroma - the vector id is the MongoDB chunk id
    await upsertChunks(
      saved.map((chunk, i) => ({
        id: chunk._id.toString(),
        documentId,
        documentTitle: document.title,
        chunkIndex: chunk.chunkIndex,
        pageNumber: chunk.pageNumber ?? null,
        text: chunk.text,
        embedding: vectors[i]!,
      })),
    );

    document.status = 'ready';
    document.chunkCount = chunks.length;
    document.pageCount = pageCount;
    document.embeddingModel = env.GEMINI_EMBEDDING_MODEL;
    document.processedAt = new Date();
    await document.save();

    const tokens = chunks.reduce((sum, c) => sum + c.tokenEstimate, 0);
    log.info({ chunks: chunks.length, pages: pageCount, estTokens: tokens, ms: Date.now() - started }, 'Document indexed');
  } catch (error) {
    const message = error instanceof Error ? error.message : String(error);
    log.error({ err: error }, 'Ingestion failed');
    await DocumentModel.updateOne(
      { _id: document._id },
      { $set: { status: 'failed', error: message.slice(0, 500), chunkCount: 0 } },
    );
  }
}
