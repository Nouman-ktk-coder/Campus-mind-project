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
  services/             business logic (later: ingestion, chunking, embeddings, retrieval, chat)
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
| chromadb | vector database client (`npm run chroma` starts a local server) |
| mongoose | MongoDB: document metadata and status |

## Plan

1. Setup - done
2. MongoDB connection + entities - done
3. Upload documents (multer) + store metadata (MongoDB)
4. Extract text (PDF/DOCX/MD/TXT) and split into chunks
5. Embed chunks with Gemini and store them in Chroma
6. Ask a question: embed -> retrieve top-k -> answer with citations
7. Production touches: streaming, "not found" handling, caching, evaluation

## Data model (MongoDB)

| Collection | Holds | Key indexes |
|---|---|---|
| `documents` | one row per uploaded file: title, type, size, sha256, storagePath, status, tags, chunkCount | `sha256` unique (no duplicates), `createdAt`, `status`, `tags` |
| `chunks` | text pieces of each document: documentId, chunkIndex, text, pageNumber, tokenEstimate | `documentId + chunkIndex` unique |
| `conversations` | chat sessions with embedded messages, citations and token usage | `updatedAt`, TTL on `expiresAt` (30 days) |

Chroma stores the vectors of the chunks (vector id = chunk `_id`); MongoDB stays the source of truth.

Health: `GET /api/health` (process up) and `GET /api/health/ready` (MongoDB reachable; 503 if not).
