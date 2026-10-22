import { Schema, model, type HydratedDocument, type InferSchemaType } from 'mongoose';

/**
 * One piece of a document's text (a few hundred tokens). MongoDB is the source of truth for chunks;
 * Chroma holds the same chunks as vectors for similarity search, using this chunk's _id as the vector id.
 *
 * Keeping chunks here too means we can:
 *  - re-embed with a new model without re-parsing files
 *  - show the exact cited text and page in answers
 *  - rebuild the Chroma index if it is lost
 */
const chunkSchema = new Schema(
  {
    documentId: { type: Schema.Types.ObjectId, ref: 'Document', required: true },
    /** Position within the document (0, 1, 2...) */
    chunkIndex: { type: Number, required: true, min: 0 },
    text: { type: String, required: true },
    /** Page the chunk starts on (PDFs); null for formats without pages */
    pageNumber: { type: Number, default: null },
    /** Rough token count (characters / 4) - used to budget how many chunks fit in a prompt */
    tokenEstimate: { type: Number, required: true, min: 0 },
    /** Hash of the text - unchanged chunks don't need new embeddings */
    contentHash: { type: String, required: true },
  },
  { collection: 'chunks', timestamps: { createdAt: true, updatedAt: false } },
);

chunkSchema.index({ documentId: 1, chunkIndex: 1 }, { unique: true });

export type ChunkRecord = InferSchemaType<typeof chunkSchema>;
export type ChunkEntity = HydratedDocument<ChunkRecord>;
export const ChunkModel = model('Chunk', chunkSchema);
