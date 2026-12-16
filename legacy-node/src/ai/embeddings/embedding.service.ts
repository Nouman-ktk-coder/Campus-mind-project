import { env } from '../../config/env.ts';
import { logger } from '../../lib/logger.ts';
import { getGemini } from '../gemini/gemini.client.ts';
import { withRetry } from '../utils/retry.ts';

/**
 * Turns text into vectors (lists of numbers) that capture meaning: texts about the same thing get vectors that
 * point in a similar direction, even with different words ("annual leave" ~ "vacation days").
 *
 * Documents and questions are embedded differently on purpose ("asymmetric" retrieval):
 *  - gemini-embedding-001: taskType RETRIEVAL_DOCUMENT vs RETRIEVAL_QUERY
 *  - gemini-embedding-2:   a text prefix ("title: ... | text: ..." vs "task: question answering | query: ...")
 */
export type EmbeddingPurpose = 'document' | 'query';

export interface EmbeddingInput {
  text: string;
  /** Document title - gemini-embedding-2 uses it as extra context */
  title?: string;
}

const usesTaskPrefix = (model: string): boolean => model.startsWith('gemini-embedding-2');

function formatText(input: EmbeddingInput, purpose: EmbeddingPurpose, model: string): string {
  if (!usesTaskPrefix(model)) return input.text;
  return purpose === 'query'
    ? `task: question answering | query: ${input.text}`
    : `title: ${input.title?.trim() || 'none'} | text: ${input.text}`;
}

/** Embeds many texts, EMBEDDING_BATCH_SIZE per API call. Returns one unit-length vector per input, same order. */
export async function embedTexts(inputs: EmbeddingInput[], purpose: EmbeddingPurpose): Promise<number[][]> {
  const model = env.GEMINI_EMBEDDING_MODEL;
  const vectors: number[][] = [];
  const started = Date.now();

  for (let start = 0; start < inputs.length; start += env.EMBEDDING_BATCH_SIZE) {
    const batch = inputs.slice(start, start + env.EMBEDDING_BATCH_SIZE);

    const response = await withRetry(
      () =>
        getGemini().models.embedContent({
          model,
          // One Content per text = one embedding per text (a plain list could be merged into one vector)
          contents: batch.map((input) => ({ role: 'user', parts: [{ text: formatText(input, purpose, model) }] })),
          config: {
            outputDimensionality: env.EMBEDDING_DIMENSIONS,
            ...(usesTaskPrefix(model) ? {} : { taskType: purpose === 'query' ? 'RETRIEVAL_QUERY' : 'RETRIEVAL_DOCUMENT' }),
          },
        }),
      { label: 'gemini.embedContent' },
    );

    const embeddings = response.embeddings ?? [];
    if (embeddings.length !== batch.length) {
      throw new Error(`Embedding API returned ${embeddings.length} vectors for ${batch.length} texts`);
    }
    for (const embedding of embeddings) {
      const values = embedding.values ?? [];
      if (values.length !== env.EMBEDDING_DIMENSIONS) {
        throw new Error(`Expected ${env.EMBEDDING_DIMENSIONS} dimensions, got ${values.length}`);
      }
      vectors.push(normalize(values));
    }
  }

  logger.debug({ model, purpose, count: inputs.length, ms: Date.now() - started }, 'Embedded texts');
  return vectors;
}

export const embedDocuments = (inputs: EmbeddingInput[]): Promise<number[][]> => embedTexts(inputs, 'document');

export async function embedQuery(question: string): Promise<number[]> {
  const [vector] = await embedTexts([{ text: question }], 'query');
  if (!vector) throw new Error('No embedding returned for the question');
  return vector;
}

/**
 * Scales a vector to length 1. Required for gemini-embedding-001 below 3072 dimensions; with unit vectors,
 * cosine similarity is just the dot product.
 */
export function normalize(vector: number[]): number[] {
  const length = Math.sqrt(vector.reduce((sum, value) => sum + value * value, 0));
  return length === 0 ? vector : vector.map((value) => value / length);
}
