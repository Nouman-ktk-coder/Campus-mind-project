import { ChromaClient, type Collection } from 'chromadb';
import { env } from '../../config/env.ts';

const url = new URL(env.CHROMA_URL);

/** Connection to the Chroma server (start it locally with: npm run chroma). */
export const chroma = new ChromaClient({
  host: url.hostname,
  port: Number(url.port || (url.protocol === 'https:' ? 443 : 80)),
  ssl: url.protocol === 'https:',
});

let collectionPromise: Promise<Collection> | undefined;

/**
 * The collection that holds all chunk vectors. Opened once and reused.
 *
 * It records which embedding model and vector size created it: vectors from different models are not comparable,
 * so mixing them would silently return wrong results. A mismatch stops with a clear error instead.
 */
export function getCollection(): Promise<Collection> {
  collectionPromise ??= openCollection().catch((error: unknown) => {
    collectionPromise = undefined; // allow a retry later (e.g. Chroma was not started yet)
    throw error;
  });
  return collectionPromise;
}

async function openCollection(): Promise<Collection> {
  const collection = await chroma.getOrCreateCollection({
    name: env.CHROMA_COLLECTION,
    configuration: { hnsw: { space: 'cosine' } }, // compare vectors by angle (cosine distance)
    embeddingFunction: null, // we always pass our own Gemini vectors; Chroma must not embed anything itself
    metadata: { embeddingModel: env.GEMINI_EMBEDDING_MODEL, dimensions: env.EMBEDDING_DIMENSIONS },
  });

  const metadata = collection.metadata ?? {};
  if (metadata.embeddingModel !== env.GEMINI_EMBEDDING_MODEL || metadata.dimensions !== env.EMBEDDING_DIMENSIONS) {
    throw new Error(
      `Chroma collection "${env.CHROMA_COLLECTION}" was built with ${String(metadata.embeddingModel)} ` +
        `(${String(metadata.dimensions)} dims), but the app is configured for ${env.GEMINI_EMBEDDING_MODEL} ` +
        `(${env.EMBEDDING_DIMENSIONS} dims). Use a new CHROMA_COLLECTION name and re-index the documents.`,
    );
  }
  return collection;
}

/** Used by the readiness check. */
export async function isChromaUp(): Promise<boolean> {
  try {
    await chroma.heartbeat();
    return true;
  } catch {
    return false;
  }
}
