import { env } from '../../config/env.ts';
import { HttpError } from '../../lib/http-error.ts';
import { logger } from '../../lib/logger.ts';
import { getGemini } from '../gemini/gemini.client.ts';
import { isRetryable, withRetry } from '../utils/retry.ts';

export interface ChatTurn {
  role: 'user' | 'model';
  text: string;
}

export interface GeneratedAnswer {
  text: string;
  model: string;
  promptTokens: number;
  cachedTokens: number;
  outputTokens: number;
  thoughtTokens: number;
  latencyMs: number;
  finishReason: string | null;
}

/**
 * One call to the chat model. Transient failures are retried; if the main model stays unavailable,
 * the fallback model answers instead (a slightly weaker answer beats an error).
 */
export async function generateAnswer(systemInstruction: string, turns: ChatTurn[]): Promise<GeneratedAnswer> {
  const gemini = getGemini(); // throws a clear 503 if the API key is missing
  const models = [...new Set([env.GEMINI_CHAT_MODEL, env.GEMINI_FALLBACK_MODEL])];
  let lastError: unknown;

  for (const model of models) {
    const started = Date.now();
    try {
      const response = await withRetry(
        () =>
          gemini.models.generateContent({
            model,
            contents: turns.map((turn) => ({ role: turn.role, parts: [{ text: turn.text }] })),
            config: {
              systemInstruction,
              temperature: 0.2, // low = stick closely to the sources
              maxOutputTokens: env.ANSWER_MAX_OUTPUT_TOKENS,
            },
          }),
        { label: `gemini.generateContent(${model})`, attempts: 2 },
      );

      const usage = response.usageMetadata;
      const answer: GeneratedAnswer = {
        text: response.text?.trim() ?? '',
        model,
        promptTokens: usage?.promptTokenCount ?? 0,
        cachedTokens: usage?.cachedContentTokenCount ?? 0,
        outputTokens: usage?.candidatesTokenCount ?? 0,
        thoughtTokens: usage?.thoughtsTokenCount ?? 0,
        latencyMs: Date.now() - started,
        finishReason: response.candidates?.[0]?.finishReason ?? null,
      };
      logger.info(
        {
          model,
          promptTokens: answer.promptTokens,
          cachedTokens: answer.cachedTokens,
          outputTokens: answer.outputTokens,
          thoughtTokens: answer.thoughtTokens,
          ms: answer.latencyMs,
        },
        'Answer generated',
      );
      if (answer.text) return answer;
      // Empty answer (e.g. the token limit was used up by thinking): try the next model.
      lastError = new HttpError(502, `The model returned no answer (finish reason: ${answer.finishReason})`);
      logger.warn({ model, finishReason: answer.finishReason }, 'Empty answer, trying fallback');
    } catch (error) {
      lastError = error;
      const status = (error as { status?: number }).status;
      // 404 = model name unknown/retired: the fallback may still work. Other 4xx won't succeed anywhere.
      if (!isRetryable(error) && status !== 404) break;
      logger.warn({ model, status }, 'Chat model unavailable, trying fallback');
    }
  }

  if (lastError instanceof HttpError) throw lastError;
  logger.error({ err: lastError }, 'All chat models failed');
  const status = (lastError as { status?: number } | undefined)?.status;
  if (status && status >= 400 && status < 500 && status !== 429) {
    throw new HttpError(502, 'The AI provider rejected the request. Check GEMINI_API_KEY and the model names in .env.');
  }
  throw new HttpError(503, 'The AI model is busy right now. Please try again in a moment.');
}
