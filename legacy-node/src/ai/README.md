# src/ai - the AI layer

Everything that talks to Gemini, LangChain or Chroma lives here. Routes and services elsewhere import from
`src/ai/index.ts` only, so this folder can change (another model, another vector DB) without touching them.

```
ai/
  gemini/
    gemini.client.ts          one shared Gemini SDK client (needs GEMINI_API_KEY)
  chunking/
    text-chunker.ts           LangChain RecursiveCharacterTextSplitter: text -> ~500-token chunks with overlap
  embeddings/
    embedding.service.ts      text -> vectors (documents vs questions embedded differently), batching, retries
  vector-store/
    chroma.client.ts          Chroma connection + the collection (guards against mixing embedding models)
    vector-store.service.ts   upsert chunks, similarity search, delete by document, count
    vector-store.types.ts     ChunkVector, VectorMatch, SearchOptions
  prompts/
    rag.prompt.ts             the grounding rules (system instruction) + how sources are numbered for citations
  generation/
    answer-generator.ts       one Gemini chat call: retries, fallback model, token usage logging
  utils/
    retry.ts                  retry transient errors (429/5xx) with exponential backoff + jitter
    tokens.ts                 rough token estimate (chars / 4)
  index.ts                    what the rest of the app may use
```

## How the pieces connect

```
Ingestion:  sections (pages) -> chunkSections() -> embedDocuments() -> upsertChunks()       -> Chroma
Question:   question         -> embedQuery()    -> searchSimilar()  -> top-k chunks
            -> buildUserPrompt() (numbered sources) -> generateAnswer() -> answer with [n] citations
```

## Try it

```powershell
npm run chroma:docker # terminal 1: Chroma server on http://localhost:8000 (Docker)
# or without Docker:  py -m pip install chromadb  then  chroma run --path ./chroma-data
npm run ai:smoke      # terminal 2: chunks a sample handbook, embeds it, searches it, cleans up
```
