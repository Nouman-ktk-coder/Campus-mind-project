import { apiRequest } from './client';
import type { ChatAnswer, DocumentItem, DocumentList, Health } from './types';

export const documindApi = {
  health: () => apiRequest<Health>('/health'),

  listDocuments: () => apiRequest<DocumentList>('/documents'),
  uploadDocument: (file: File, tags: string) => {
    const form = new FormData();
    form.append('file', file);
    if (tags.trim()) form.append('tags', tags);
    return apiRequest<DocumentItem>('/documents', { method: 'POST', body: form });
  },
  deleteDocument: (id: string) => apiRequest<void>(`/documents/${id}`, { method: 'DELETE' }),
  reprocessDocument: (id: string) => apiRequest<DocumentItem>(`/documents/${id}/reprocess`, { method: 'POST' }),

  /** Pass the conversationId from the previous answer to ask a follow-up in the same conversation. */
  ask: (question: string, conversationId?: string) =>
    apiRequest<ChatAnswer>('/chat', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ question, conversationId }),
    }),
};
