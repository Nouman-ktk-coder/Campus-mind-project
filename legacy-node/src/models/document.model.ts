import { Schema, model, type HydratedDocument, type InferSchemaType } from 'mongoose';

/**
 * One uploaded file. The file itself lives on disk (storagePath); its searchable pieces live in the
 * chunks collection and in Chroma.
 *
 * Lifecycle:  uploaded -> processing -> ready   (or failed, with `error` set)
 */
export const DOCUMENT_STATUSES = ['uploaded', 'processing', 'ready', 'failed'] as const;
export type DocumentStatus = (typeof DOCUMENT_STATUSES)[number];

const documentSchema = new Schema(
  {
    title: { type: String, required: true, trim: true, maxlength: 200 },
    originalName: { type: String, required: true },
    mimeType: { type: String, required: true },
    sizeBytes: { type: Number, required: true, min: 0 },

    /** SHA-256 of the file content: the same file is never stored or embedded twice. */
    sha256: { type: String, required: true },

    /** Path relative to UPLOAD_DIR, e.g. "2026/10/<id>.pdf" */
    storagePath: { type: String, required: true },

    status: { type: String, enum: [...DOCUMENT_STATUSES], default: 'uploaded', required: true },
    tags: { type: [String], default: [] },

    /** Filled by the ingestion pipeline (step 3-4). */
    pageCount: { type: Number, default: null },
    chunkCount: { type: Number, default: 0 },
    /** Which embedding model produced this document's vectors - changing models means re-embedding. */
    embeddingModel: { type: String, default: null },
    processedAt: { type: Date, default: null },
    error: { type: String, default: null },
  },
  { collection: 'documents', timestamps: true },
);

documentSchema.index({ sha256: 1 }, { unique: true });
documentSchema.index({ createdAt: -1 }); // newest-first listing
documentSchema.index({ status: 1 });
documentSchema.index({ tags: 1 });

export type DocumentRecord = InferSchemaType<typeof documentSchema>;
export type DocumentEntity = HydratedDocument<DocumentRecord>;
export const DocumentModel = model('Document', documentSchema);
