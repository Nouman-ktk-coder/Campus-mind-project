/** A chunk ready to be stored: its text, where it came from, and its embedding. */
export interface ChunkVector {
  /** MongoDB chunk _id - the same id in both stores */
  id: string;
  documentId: string;
  documentTitle: string;
  chunkIndex: number;
  pageNumber: number | null;
  text: string;
  embedding: number[];
}

/** One search result. score = cosine similarity: 1 = same meaning, ~0 = unrelated. */
export interface VectorMatch {
  chunkId: string;
  documentId: string;
  documentTitle: string;
  chunkIndex: number;
  pageNumber: number | null;
  text: string;
  score: number;
}

export interface SearchOptions {
  topK?: number;
  /** Only search inside these documents */
  documentIds?: string[];
  /** Drop matches below this similarity (0-1) - weak matches make answers worse, not better */
  minScore?: number;
}
