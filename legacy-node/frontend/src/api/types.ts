/** Response shapes of the DocuMind API. */

export interface Health {
  status: 'ok';
  uptimeSeconds: number;
  timestamp: string;
}

export type DocumentStatus = 'uploaded' | 'processing' | 'ready' | 'failed';

export interface DocumentItem {
  id: string;
  title: string;
  originalName: string;
  mimeType: string;
  sizeBytes: number;
  status: DocumentStatus;
  tags: string[];
  chunkCount: number;
  error?: string | null;
  createdAt: string;
}

export interface DocumentList {
  items: DocumentItem[];
  total: number;
}

export interface Citation {
  documentId: string;
  chunkId?: string;
  title: string;
  page?: number | null;
  snippet: string;
  score?: number;
}

export interface ChatAnswer {
  conversationId: string;
  answer: string;
  sources: Citation[];
  usage?: { model: string | null; promptTokens: number; cachedTokens: number; outputTokens: number; latencyMs: number };
}
