import type { DocumentEntity } from '../../models/document.model.ts';

/** What the API returns for a document. Internal fields (sha256, storagePath) stay on the server. */
export interface DocumentDto {
  id: string;
  title: string;
  originalName: string;
  mimeType: string;
  sizeBytes: number;
  status: string;
  tags: string[];
  pageCount: number | null;
  chunkCount: number;
  embeddingModel: string | null;
  error: string | null;
  processedAt: Date | null;
  createdAt: Date;
  updatedAt: Date;
}

export function toDocumentDto(doc: DocumentEntity): DocumentDto {
  return {
    id: doc._id.toString(),
    title: doc.title,
    originalName: doc.originalName,
    mimeType: doc.mimeType,
    sizeBytes: doc.sizeBytes,
    status: doc.status,
    tags: doc.tags,
    pageCount: doc.pageCount ?? null,
    chunkCount: doc.chunkCount ?? 0,
    embeddingModel: doc.embeddingModel ?? null,
    error: doc.error ?? null,
    processedAt: doc.processedAt ?? null,
    createdAt: doc.createdAt,
    updatedAt: doc.updatedAt,
  };
}
