/** Public surface of the AI layer - the rest of the app imports from here. */
export { chunkSections, type TextChunk, type TextSection } from './chunking/text-chunker.ts';
export { embedDocuments, embedQuery, type EmbeddingInput } from './embeddings/embedding.service.ts';
export { isGeminiConfigured } from './gemini/gemini.client.ts';
export { isChromaUp } from './vector-store/chroma.client.ts';
export { countVectors, deleteDocumentVectors, searchSimilar, upsertChunks } from './vector-store/vector-store.service.ts';
export type { ChunkVector, SearchOptions, VectorMatch } from './vector-store/vector-store.types.ts';
export { generateAnswer, type ChatTurn, type GeneratedAnswer } from './generation/answer-generator.ts';
export { buildUserPrompt, NOT_FOUND_ANSWER, RAG_SYSTEM_INSTRUCTION } from './prompts/rag.prompt.ts';
export { estimateTokens } from './utils/tokens.ts';
