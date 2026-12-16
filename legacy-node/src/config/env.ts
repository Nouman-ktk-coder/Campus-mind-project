import { z } from 'zod';

/**
 * Every setting the app reads, validated once at startup. A missing or wrong value stops the app immediately
 * with a clear message instead of failing later in the middle of a request.
 * Values come from .env (loaded by Node's --env-file flag) or real environment variables.
 */
const EnvSchema = z.object({
  NODE_ENV: z.enum(['development', 'production', 'test']).default('development'),
  PORT: z.coerce.number().int().min(1).max(65535).default(3000),
  LOG_LEVEL: z.enum(['fatal', 'error', 'warn', 'info', 'debug', 'trace']).default('info'),
  CORS_ORIGINS: z.string().default(''),

  GEMINI_API_KEY: z.string().default(''),
  GEMINI_CHAT_MODEL: z.string().default('gemini-3.6-flash'),
  /** Used when the main chat model is overloaded or unavailable */
  GEMINI_FALLBACK_MODEL: z.string().default('gemini-3.5-flash-lite'),
  /** Upper limit for the answer (thinking tokens count against it too) */
  ANSWER_MAX_OUTPUT_TOKENS: z.coerce.number().int().min(256).max(8192).default(2048),
  GEMINI_EMBEDDING_MODEL: z.string().default('gemini-embedding-001'),
  /** Vector size. 768 is a good quality/size balance (models support 128-3072). Changing it means re-indexing. */
  EMBEDDING_DIMENSIONS: z.coerce.number().int().min(128).max(3072).default(768),
  /** How many texts are sent to the embedding API per request */
  EMBEDDING_BATCH_SIZE: z.coerce.number().int().min(1).max(100).default(32),

  /** Chunking: ~4 characters per token, so 2000 chars is about 500 tokens */
  CHUNK_SIZE_CHARS: z.coerce.number().int().min(200).max(8000).default(2000),
  CHUNK_OVERLAP_CHARS: z.coerce.number().int().min(0).max(2000).default(200),
  /** How many chunks retrieval returns per question */
  RETRIEVAL_TOP_K: z.coerce.number().int().min(1).max(20).default(5),
  /** Chunks less similar than this (cosine, 0-1) are ignored; if none remain, we answer "not found" without calling the LLM */
  RETRIEVAL_MIN_SCORE: z.coerce.number().min(0).max(1).default(0.5),
  /** How much earlier conversation (in estimated tokens) is sent with a follow-up question */
  HISTORY_TOKEN_BUDGET: z.coerce.number().int().min(0).max(8000).default(1200),

  MONGODB_URI: z
    .string()
    .regex(/^mongodb(\+srv)?:\/\//, 'must start with mongodb:// or mongodb+srv://')
    .default('mongodb://localhost:27017/documind'),
  CHROMA_URL: z.string().url().default('http://localhost:8000'),
  CHROMA_COLLECTION: z.string().min(1).default('documind-chunks'),
  UPLOAD_DIR: z.string().min(1).default('./uploads'),
  MAX_UPLOAD_MB: z.coerce.number().positive().max(100).default(20),
});

const parsed = EnvSchema.refine((e) => e.CHUNK_OVERLAP_CHARS < e.CHUNK_SIZE_CHARS, {
  message: 'must be smaller than CHUNK_SIZE_CHARS',
  path: ['CHUNK_OVERLAP_CHARS'],
}).safeParse(process.env);
if (!parsed.success) {
  const details = parsed.error.issues.map((issue) => `  ${issue.path.join('.')}: ${issue.message}`).join('\n');
  console.error(`Invalid environment variables:\n${details}`);
  process.exit(1);
}

export const env = {
  ...parsed.data,
  corsOrigins: parsed.data.CORS_ORIGINS.split(',')
    .map((origin) => origin.trim())
    .filter(Boolean),
  isProduction: parsed.data.NODE_ENV === 'production',
};

export type Env = typeof env;
