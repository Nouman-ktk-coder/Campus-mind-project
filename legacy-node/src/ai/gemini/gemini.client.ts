import { GoogleGenAI } from '@google/genai';
import { env } from '../../config/env.ts';
import { HttpError } from '../../lib/http-error.ts';

let client: GoogleGenAI | undefined;

/**
 * The one shared Gemini SDK client (embeddings now, chat answers in a later step).
 * Created on first use, so the API still starts without a key - only AI features fail.
 */
export function getGemini(): GoogleGenAI {
  if (!env.GEMINI_API_KEY) {
    throw new HttpError(503, 'GEMINI_API_KEY is not set in .env, so AI features are unavailable');
  }
  client ??= new GoogleGenAI({ apiKey: env.GEMINI_API_KEY });
  return client;
}

export const isGeminiConfigured = (): boolean => env.GEMINI_API_KEY.length > 0;
