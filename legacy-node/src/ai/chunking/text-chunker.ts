import { RecursiveCharacterTextSplitter } from '@langchain/textsplitters';
import { env } from '../../config/env.ts';
import { sha256 } from '../../lib/hash.ts';
import { estimateTokens } from '../utils/tokens.ts';

/** A block of extracted text, e.g. one PDF page (pageNumber) or a whole Markdown file (no page). */
export interface TextSection {
  text: string;
  pageNumber?: number | null;
}

export interface TextChunk {
  chunkIndex: number;
  text: string;
  pageNumber: number | null;
  tokenEstimate: number;
  contentHash: string;
}

/** Pieces shorter than this are mostly noise (page numbers, stray headers) and are skipped. */
const MIN_CHUNK_CHARS = 30;

/**
 * LangChain's RecursiveCharacterTextSplitter: it tries to cut at the most natural boundary that keeps a chunk
 * under chunkSize - paragraphs first, then lines, then sentences, then words. Consecutive chunks share
 * chunkOverlap characters, so a sentence cut at a boundary still appears whole in one of them.
 */
const splitter = new RecursiveCharacterTextSplitter({
  chunkSize: env.CHUNK_SIZE_CHARS,
  chunkOverlap: env.CHUNK_OVERLAP_CHARS,
  separators: ['\n\n', '\n', '. ', '? ', '! ', '; ', ', ', ' ', ''],
});

/**
 * Splits each section separately, so every chunk knows the page it came from (needed for citations).
 * chunkIndex runs across the whole document: 0, 1, 2...
 */
export async function chunkSections(sections: TextSection[]): Promise<TextChunk[]> {
  const chunks: TextChunk[] = [];

  for (const section of sections) {
    const cleaned = normalizeWhitespace(section.text);
    if (!cleaned) continue;

    for (const piece of await splitter.splitText(cleaned)) {
      const text = piece.trim();
      if (text.length < MIN_CHUNK_CHARS) continue;
      chunks.push({
        chunkIndex: chunks.length,
        text,
        pageNumber: section.pageNumber ?? null,
        tokenEstimate: estimateTokens(text),
        contentHash: sha256(text),
      });
    }
  }
  return chunks;
}

/** Unifies line endings and collapses runs of spaces/blank lines left over from PDF extraction. */
export function normalizeWhitespace(text: string): string {
  return text
    .replace(/\r\n?/g, '\n')
    .replace(/[ \t ]+/g, ' ')
    .replace(/ *\n */g, '\n')
    .replace(/\n{3,}/g, '\n\n')
    .trim();
}
