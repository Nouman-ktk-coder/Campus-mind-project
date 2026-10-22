/** Response shapes. Health exists today; the others describe the endpoints we build in the next steps. */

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
  title: string;
  page?: number;
  snippet: string;
  score?: number;
}

export interface ChatAnswer {
  answer: string;
  sources: Citation[];
  usage?: { promptTokens: number; outputTokens: number; model: string };
}
