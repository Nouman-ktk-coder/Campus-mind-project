import { Schema, model, type HydratedDocument, type InferSchemaType } from 'mongoose';

/**
 * A chat session on the Ask page. Messages are embedded in the conversation (always read together).
 * Only the question and the final answer are stored - never the retrieved chunks or the full prompt,
 * so history stays small and cheap to send back to the model.
 */
export const MESSAGE_ROLES = ['user', 'assistant'] as const;
export type MessageRole = (typeof MESSAGE_ROLES)[number];

/** A source the answer used: shown as [1], [2]... under the answer. */
const citationSchema = new Schema(
  {
    documentId: { type: Schema.Types.ObjectId, ref: 'Document', required: true },
    chunkId: { type: Schema.Types.ObjectId, ref: 'Chunk', required: true },
    title: { type: String, required: true },
    pageNumber: { type: Number, default: null },
    /** Similarity score from the vector search (higher = closer match) */
    score: { type: Number, default: null },
  },
  { _id: false },
);

const messageSchema = new Schema(
  {
    role: { type: String, enum: [...MESSAGE_ROLES], required: true },
    content: { type: String, required: true, maxlength: 20_000 },
    citations: { type: [citationSchema], default: [] },
    /** Token usage of the model call that produced this answer (assistant messages only) */
    usage: {
      model: { type: String },
      promptTokens: { type: Number },
      outputTokens: { type: Number },
      latencyMs: { type: Number },
    },
  },
  { timestamps: { createdAt: true, updatedAt: false } },
);

const conversationSchema = new Schema(
  {
    title: { type: String, required: true, trim: true, maxlength: 120 },
    messages: { type: [messageSchema], default: [] },
    /** Rolling summary of older messages, so long chats don't resend everything (token optimisation) */
    summary: { type: String, default: null },
    /** Conversations are deleted automatically 30 days after the last message (TTL index) */
    expiresAt: { type: Date, required: true },
  },
  { collection: 'conversations', timestamps: true },
);

conversationSchema.index({ updatedAt: -1 });
conversationSchema.index({ expiresAt: 1 }, { expireAfterSeconds: 0 });

export const CONVERSATION_RETENTION_DAYS = 30;

export type ConversationRecord = InferSchemaType<typeof conversationSchema>;
export type ConversationEntity = HydratedDocument<ConversationRecord>;
export const ConversationModel = model('Conversation', conversationSchema);
