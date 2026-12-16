import { env } from '../../config/env.ts';
import { getCollection } from './chroma.client.ts';
import type { ChunkVector, SearchOptions, VectorMatch } from './vector-store.types.ts';

const UPSERT_BATCH_SIZE = 100;

/**
 * Stores chunk vectors. "Upsert" = insert or replace by id, so re-processing a document is safe (idempotent).
 * Chroma keeps three things per chunk: the vector (for search), the text (to show/cite), and metadata (to filter).
 */
export async function upsertChunks(chunks: ChunkVector[]): Promise<void> {
  if (chunks.length === 0) return;
  const collection = await getCollection();

  for (let start = 0; start < chunks.length; start += UPSERT_BATCH_SIZE) {
    const batch = chunks.slice(start, start + UPSERT_BATCH_SIZE);
    await collection.upsert({
      ids: batch.map((c) => c.id),
      embeddings: batch.map((c) => c.embedding),
      documents: batch.map((c) => c.text),
      metadatas: batch.map((c) => {
        const metadata: Record<string, string | number> = {
          documentId: c.documentId,
          documentTitle: c.documentTitle,
          chunkIndex: c.chunkIndex,
        };
        if (c.pageNumber !== null) metadata.pageNumber = c.pageNumber; // Chroma metadata can't hold null
        return metadata;
      }),
    });
  }
}

/** Finds the chunks whose meaning is closest to the query vector, best match first. */
export async function searchSimilar(queryEmbedding: number[], options: SearchOptions = {}): Promise<VectorMatch[]> {
  const { topK = env.RETRIEVAL_TOP_K, documentIds, minScore = 0 } = options;
  const collection = await getCollection();

  const result = await collection.query({
    queryEmbeddings: [queryEmbedding],
    nResults: topK,
    ...(documentIds?.length ? { where: { documentId: { $in: documentIds } } } : {}),
  });

  // Results come back per query vector; we sent one, so read index [0].
  const ids = result.ids[0] ?? [];
  const texts = result.documents[0] ?? [];
  const metadatas = result.metadatas[0] ?? [];
  const distances = result.distances?.[0] ?? [];

  const matches: VectorMatch[] = ids.map((id, i) => {
    const metadata = metadatas[i] ?? {};
    const pageNumber = metadata.pageNumber;
    return {
      chunkId: id,
      documentId: String(metadata.documentId ?? ''),
      documentTitle: String(metadata.documentTitle ?? ''),
      chunkIndex: Number(metadata.chunkIndex ?? 0),
      pageNumber: typeof pageNumber === 'number' ? pageNumber : null,
      text: texts[i] ?? '',
      score: 1 - (distances[i] ?? 1), // cosine distance -> similarity
    };
  });

  return matches.filter((m) => m.score >= minScore);
}

/** Removes every vector of a document (when the document is deleted or re-processed). */
export async function deleteDocumentVectors(documentId: string): Promise<void> {
  const collection = await getCollection();
  await collection.delete({ where: { documentId } });
}

export async function countVectors(): Promise<number> {
  const collection = await getCollection();
  return collection.count();
}
