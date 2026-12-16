/**
 * End-to-end check of the AI layer, without MongoDB or the HTTP API:
 *   sample text -> chunks (LangChain) -> embeddings (Gemini) -> Chroma -> search -> cleanup
 *
 * Run:  npm run chroma:docker   (or: chroma run --path ./chroma-data via the Python package)
 *       npm run ai:smoke
 */
import { randomUUID } from 'node:crypto';
import {
  chunkSections,
  deleteDocumentVectors,
  embedDocuments,
  embedQuery,
  searchSimilar,
  upsertChunks,
  type ChunkVector,
} from '../src/ai/index.ts';

const DOCUMENT_ID = `smoke-test-${randomUUID()}`;
const TITLE = 'Sample Employee Handbook';

const pages = [
  {
    pageNumber: 1,
    text: `Annual leave. Every full-time employee receives 20 days of paid annual leave per calendar year.
After three years of service this increases to 25 days. Unused leave of up to 5 days can be carried over
to the next year; anything above that expires on 31 March.`,
  },
  {
    pageNumber: 2,
    text: `Expenses. Travel and meal expenses are reimbursed when submitted within 30 days with receipts.
Expenses above 500 USD must be approved by your line manager before you spend the money.
Alcohol is never reimbursed.`,
  },
  {
    pageNumber: 3,
    text: `Remote work. Employees may work from home up to three days per week. Core collaboration hours are
10:00 to 15:00 local time. Company laptops must use the VPN when connected to public Wi-Fi.`,
  },
];

const questions = [
  'How many vacation days do I get?', // note: the text says "annual leave", not "vacation"
  'Who has to approve a large expense?',
  'Can I work from home?',
  'What is the capital of France?', // unrelated: expect low scores
];

async function main() {
  console.log('1) Chunking with LangChain...');
  const chunks = await chunkSections(pages);
  console.log(`   ${chunks.length} chunks (${chunks.map((c) => `~${c.tokenEstimate} tokens`).join(', ')})`);

  console.log('2) Embedding chunks with Gemini...');
  const vectors = await embedDocuments(chunks.map((c) => ({ text: c.text, title: TITLE })));
  console.log(`   ${vectors.length} vectors of ${vectors[0]?.length} numbers, e.g. [${vectors[0]?.slice(0, 4).map((v) => v.toFixed(3)).join(', ')}, ...]`);

  console.log('3) Storing in Chroma...');
  const records: ChunkVector[] = chunks.map((chunk, i) => ({
    id: `${DOCUMENT_ID}-${chunk.chunkIndex}`,
    documentId: DOCUMENT_ID,
    documentTitle: TITLE,
    chunkIndex: chunk.chunkIndex,
    pageNumber: chunk.pageNumber,
    text: chunk.text,
    embedding: vectors[i]!,
  }));
  await upsertChunks(records);

  try {
    console.log('4) Searching...');
    for (const question of questions) {
      const matches = await searchSimilar(await embedQuery(question), { topK: 2, documentIds: [DOCUMENT_ID] });
      console.log(`\n   Q: ${question}`);
      for (const match of matches) {
        console.log(`      score ${match.score.toFixed(3)}  p.${match.pageNumber}  "${match.text.slice(0, 70).replace(/\s+/g, ' ')}..."`);
      }
    }
  } finally {
    await deleteDocumentVectors(DOCUMENT_ID);
    console.log('\n5) Cleaned up the test vectors. All good.');
  }
}

main().catch((error: unknown) => {
  console.error('\nSmoke test failed:', error instanceof Error ? error.message : error);
  console.error('Check: is Chroma running on CHROMA_URL (npm run chroma:docker) and is GEMINI_API_KEY set in .env?');
  process.exit(1);
});
