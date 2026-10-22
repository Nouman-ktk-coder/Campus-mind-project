import { apiRequest } from './client';
import type { ChatAnswer, DocumentItem, DocumentList, Health } from './types';

export const documindApi = {
  health: () => apiRequest<Health>('/health'),

  // Step 2
  listDocuments: () => apiRequest<DocumentList>('/documents'),
  uploadDocument: (file: File, tags: string) => {
    const form = new FormData();
    form.append('file', file);
    if (tags.trim()) form.append('tags', tags);
    return apiRequest<DocumentItem>('/documents', { method: 'POST', body: form });
  },
  deleteDocument: (id: string) => apiRequest<void>(`/documents/${id}`, { method: 'DELETE' }),

  // Step 5
  ask: (question: string) =>
    apiRequest<ChatAnswer>('/chat', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ question }),
    }),
};
