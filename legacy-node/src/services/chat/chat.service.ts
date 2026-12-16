import { Types } from 'mongoose';
import {
  buildUserPrompt,
  embedQuery,
  estimateTokens,
  generateAnswer,
  NOT_FOUND_ANSWER,
  RAG_SYSTEM_INSTRUCTION,
  searchSimilar,
  type ChatTurn,
  type VectorMatch,
} from '../../ai/index.ts';
import { env } from '../../config/env.ts';
import { HttpError } from '../../lib/http-error.ts';
import { DocumentModel } from '../../models/document.model.ts';
import {
  CONVERSATION_RETENTION_DAYS,
  ConversationModel,
  type ConversationEntity,
} from '../../models/conversation.model.ts';

export interface AskInput {
  question: string;
  conversationId?: string;
  /** Limit the search to these documents */
  documentIds?: string[];
}

export interface SourceDto {
  documentId: string;
  chunkId: string;
  title: string;
  page: number | null;
  snippet: string;
  score: number;
}

export interface AskResult {
  conversationId: string;
  answer: string;
  sources: SourceDto[];
  usage: { model: string | null; promptTokens: number; cachedTokens: number; outputTokens: number; latencyMs: number };
}

const SNIPPET_CHARS = 420;

/**
 * Answers one question with RAG:
 *  1. load the conversation (for follow-ups)
 *  2. embed the question and retrieve the most similar chunks from Chroma
 *  3. nothing relevant? answer "not found" WITHOUT calling the LLM
 *  4. otherwise: system rules + recent history + numbered sources + question -> Gemini
 *  5. save the question and answer (with citations and token usage)
 */
export async function ask(input: AskInput): Promise<AskResult> {
  const question = input.question.trim();
  const conversation = input.conversationId ? await loadConversation(input.conversationId) : null;

  // Follow-ups like "and after 3 years?" mean little alone, so the previous question is added to the search text.
  const previousQuestion = conversation?.messages.filter((m) => m.role === 'user').at(-1)?.content;
  const searchText = previousQuestion ? `${previousQuestion}\n${question}` : question;

  const matches = await retrieve(searchText, input.documentIds);

  let answerText = NOT_FOUND_ANSWER;
  let usage: AskResult['usage'] = { model: null, promptTokens: 0, cachedTokens: 0, outputTokens: 0, latencyMs: 0 };

  if (matches.length > 0) {
    const turns: ChatTurn[] = [
      ...historyTurns(conversation),
      { role: 'user', text: buildUserPrompt(question, matches) },
    ];
    const answer = await generateAnswer(RAG_SYSTEM_INSTRUCTION, turns);
    answerText = answer.text;
    usage = {
      model: answer.model,
      promptTokens: answer.promptTokens,
      cachedTokens: answer.cachedTokens,
      outputTokens: answer.outputTokens,
      latencyMs: answer.latencyMs,
    };
  }

  const sources: SourceDto[] = matches.map((m) => ({
    documentId: m.documentId,
    chunkId: m.chunkId,
    title: m.documentTitle,
    page: m.pageNumber,
    snippet: m.text.length > SNIPPET_CHARS ? `${m.text.slice(0, SNIPPET_CHARS).trimEnd()}…` : m.text,
    score: Math.round(m.score * 1000) / 1000,
  }));

  const saved = await saveTurn(conversation, question, answerText, sources, usage);
  return { conversationId: saved._id.toString(), answer: answerText, sources, usage };
}

/** Vector search, then drop weak matches and chunks whose document was deleted or is not ready. */
async function retrieve(searchText: string, documentIds?: string[]): Promise<VectorMatch[]> {
  const queryVector = await embedQuery(searchText);
  const matches = await searchSimilar(queryVector, {
    topK: env.RETRIEVAL_TOP_K,
    minScore: env.RETRIEVAL_MIN_SCORE,
    documentIds,
  });
  if (matches.length === 0) return [];

  const ids = [...new Set(matches.map((m) => m.documentId))].filter((id) => Types.ObjectId.isValid(id));
  const ready = await DocumentModel.find({ _id: { $in: ids }, status: 'ready' }).select('_id').lean();
  const readyIds = new Set(ready.map((d) => d._id.toString()));
  return matches.filter((m) => readyIds.has(m.documentId));
}

/** Recent turns, newest last, within HISTORY_TOKEN_BUDGET. Older turns are summarised later (not yet). */
function historyTurns(conversation: ConversationEntity | null): ChatTurn[] {
  if (!conversation || env.HISTORY_TOKEN_BUDGET === 0) return [];
  const turns: ChatTurn[] = [];
  let budget = env.HISTORY_TOKEN_BUDGET;

  for (const message of [...conversation.messages].reverse()) {
    const cost = estimateTokens(message.content);
    if (cost > budget) break;
    budget -= cost;
    turns.unshift({ role: message.role === 'assistant' ? 'model' : 'user', text: message.content });
  }
  // The conversation sent to the model must start with a user turn.
  while (turns[0]?.role === 'model') turns.shift();
  return turns;
}

async function loadConversation(id: string): Promise<ConversationEntity> {
  if (!Types.ObjectId.isValid(id)) throw new HttpError(400, 'Invalid conversationId');
  const conversation = await ConversationModel.findById(id);
  if (!conversation) throw new HttpError(404, 'Conversation not found (it may have expired)');
  return conversation;
}

async function saveTurn(
  conversation: ConversationEntity | null,
  question: string,
  answer: string,
  sources: SourceDto[],
  usage: AskResult['usage'],
): Promise<ConversationEntity> {
  const target =
    conversation ?? new ConversationModel({ title: question.slice(0, 120), messages: [], expiresAt: new Date() });

  target.messages.push({ role: 'user', content: question });
  target.messages.push({
    role: 'assistant',
    content: answer,
    citations: sources.map((s) => ({
      documentId: new Types.ObjectId(s.documentId),
      chunkId: new Types.ObjectId(s.chunkId),
      title: s.title,
      pageNumber: s.page,
      score: s.score,
    })),
    usage: usage.model
      ? { model: usage.model, promptTokens: usage.promptTokens, outputTokens: usage.outputTokens, latencyMs: usage.latencyMs }
      : undefined,
  });
  target.expiresAt = new Date(Date.now() + CONVERSATION_RETENTION_DAYS * 24 * 60 * 60 * 1000);
  return target.save();
}

export async function getConversation(id: string) {
  const conversation = await loadConversation(id);
  return {
    id: conversation._id.toString(),
    title: conversation.title,
    messages: conversation.messages.map((m) => ({
      role: m.role,
      content: m.content,
      citations: m.citations.map((c) => ({
        documentId: c.documentId.toString(),
        chunkId: c.chunkId.toString(),
        title: c.title,
        page: c.pageNumber ?? null,
        score: c.score ?? null,
      })),
      createdAt: (m as { createdAt?: Date }).createdAt ?? null,
    })),
    updatedAt: conversation.updatedAt,
  };
}
