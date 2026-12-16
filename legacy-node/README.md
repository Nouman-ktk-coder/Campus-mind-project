# DocuMind

A RAG (retrieval-augmented generation) copilot: upload documents, then ask questions and get answers with
citations. Node 24 + Express 5 + TypeScript. Learning project, built step by step.

## Run

```powershell
copy .env.example .env     # fill in GEMINI_API_KEY later
npm install
npm run dev                # http://localhost:3000/api/health  (restarts on file save)
npm run typecheck          # TypeScript type check
```

Frontend (React + Vite, in `frontend/`), in a second terminal:

```powershell
cd frontend
npm install
npm run dev                # http://localhost:5173  - calls the API through Vite's /api proxy
```

Node 24 runs the `.ts` files directly (type stripping), so there is no build step. Because of that:
- relative imports include the extension: `import { env } from './config/env.ts'`
- type-only imports use `import type { ... }`
- no `enum`s or constructor parameter properties (`erasableSyntaxOnly` in tsconfig enforces this)

## Structure

```
frontend/               React UI (Documents + Ask pages)
src/
  server.ts             starts the HTTP server, graceful shutdown
  app.ts                Express app: security headers, CORS, JSON, logging, routes, errors
  config/env.ts         all settings, validated with zod at startup
  lib/                  logger, HttpError, mongo connection (later: gemini + chroma clients)
  models/               Mongoose entities: Document, Chunk, Conversation
  middleware/           error handler, (later: upload, validation, rate limits)
  routes/               one router per feature, mounted in routes/index.ts
  ai/                   AI layer: gemini/, chunking/ (LangChain), embeddings/, vector-store/ (Chroma),
                        prompts/ (RAG instructions), generation/ (answers + fallback) - see src/ai/README.md
  services/
    documents/          upload, list, reprocess, delete
    ingestion/          text extraction, the ingestion pipeline, background queue
    chat/               retrieval + answer + conversation history
scripts/
  ai-smoke-test.ts      npm run ai:smoke - chunk, embed, store and search a sample text
```

## Packages and what they are for

| Package | Purpose in DocuMind |
|---|---|
| express | HTTP API |
| helmet, cors, express-rate-limit | security headers, allowed origins, rate limiting |
| pino, pino-http (pino-pretty in dev) | structured logs with a request id |
| zod | validating env vars and request bodies |
| multer | file uploads (multipart/form-data) |
| pdf-parse, mammoth | extracting text from PDF and DOCX |
| @langchain/textsplitters (+ @langchain/core) | splitting text into chunks |
| @google/genai | Gemini: embeddings + chat answers |
| chromadb | vector database client. Server: `npm run chroma:docker`, or `py -m pip install chromadb` then `chroma run --path ./chroma-data` (the npm package's CLI does not support Windows x64) |
| mongoose | MongoDB: document metadata and status |

## How it works

```
Upload   POST /api/documents ──► file saved (uploads/) + record in MongoDB (status "uploaded") ──► 201
                                         │ background queue (one at a time)
                                         ▼
Ingest   extract text per page ──► chunk (LangChain) ──► chunks in MongoDB ──► embed (Gemini) ──► Chroma
         status: uploaded ──► processing ──► ready  (or failed + error, retry with /reprocess)

Ask      POST /api/chat ──► embed question ──► top-k similar chunks from Chroma (min score)
                       ├─ nothing relevant ──► "not found" answer, no LLM call
                       └─ else ──► rules + recent history + numbered sources + question ──► Gemini
                                   ──► answer with [n] citations + sources ──► saved in the conversation
```

## API

| Method | Route | What it does |
|---|---|---|
| GET | `/api/health` | Process is up |
| GET | `/api/health/ready` | MongoDB + Chroma reachable, Gemini key set (503 if not) |
| POST | `/api/documents` | Upload (multipart: `file`, optional `title`, `tags` comma-separated). PDF/DOCX/MD/TXT. Duplicate files -> 409 |
| GET | `/api/documents` | List, newest first: `?page&pageSize&status&tag&search` |
| GET | `/api/documents/:id` | One document |
| GET | `/api/documents/:id/chunks` | The chunks it was split into (see what retrieval searches) |
| POST | `/api/documents/:id/reprocess` | Run ingestion again (after a failure or a chunking change) |
| DELETE | `/api/documents/:id` | Delete vectors, chunks, record and file |
| POST | `/api/chat` | `{ question, conversationId?, documentIds? }` -> `{ conversationId, answer, sources[], usage }` |
| GET | `/api/chat/conversations/:id` | Stored conversation with citations |

Rate limits per IP: 20 questions/min, 30 uploads/min.

## Token and cost controls

- No LLM call when retrieval finds nothing above `RETRIEVAL_MIN_SCORE` (instant "not found" answer)
- Only the top `RETRIEVAL_TOP_K` chunks (~500 tokens each) go into the prompt, never whole documents
- Stable system instruction (cache-friendly); sources, history and question live in the user turn
- History limited to `HISTORY_TOKEN_BUDGET`; only questions and answers are stored, never the retrieved chunks
- Duplicate uploads rejected by SHA-256, so the same file is never embedded twice
- Embeddings batched (`EMBEDDING_BATCH_SIZE` per call); token usage logged for every answer
- Main model + cheaper fallback model (`GEMINI_FALLBACK_MODEL`) when the main one is busy

## Plan

1. Setup - done
2. MongoDB connection + entities - done
3. AI layer: LangChain chunking, Gemini embeddings, Chroma vector store - done
4. Documents API (upload, list, chunks, reprocess, delete) - done
5. Ingestion pipeline (extract, chunk, embed, index; background queue, resumes after restart) - done
6. Chat API: retrieval + grounded answers with citations + conversations - done
7. Next ideas: streaming answers (SSE), hybrid keyword+vector search, re-ranking, conversation summaries,
   an evaluation set (questions with expected sources) to measure retrieval quality

## Data model (MongoDB)

| Collection | Holds | Key indexes |
|---|---|---|
| `documents` | one row per uploaded file: title, type, size, sha256, storagePath, status, tags, chunkCount | `sha256` unique (no duplicates), `createdAt`, `status`, `tags` |
| `chunks` | text pieces of each document: documentId, chunkIndex, text, pageNumber, tokenEstimate | `documentId + chunkIndex` unique |
| `conversations` | chat sessions with embedded messages, citations and token usage | `updatedAt`, TTL on `expiresAt` (30 days) |

Chroma stores the vectors of the chunks (vector id = chunk `_id`); MongoDB stays the source of truth.

Health: `GET /api/health` (process up) and `GET /api/health/ready` (MongoDB + Chroma reachable, Gemini key set; 503 if not).
