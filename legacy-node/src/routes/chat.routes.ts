import { Router } from 'express';
import { z } from 'zod';
import { chatLimiter } from '../middleware/rate-limit.ts';
import { ask, getConversation } from '../services/chat/chat.service.ts';

export const chatRouter = Router();

const AskBody = z.object({
  question: z.string().trim().min(2, 'Ask a question').max(1000),
  conversationId: z.string().regex(/^[a-f\d]{24}$/i).optional(),
  documentIds: z.array(z.string().regex(/^[a-f\d]{24}$/i)).max(50).optional(),
});

/** POST /api/chat { question, conversationId?, documentIds? } -> { conversationId, answer, sources, usage } */
chatRouter.post('/', chatLimiter, async (req, res) => {
  res.json(await ask(AskBody.parse(req.body)));
});

/** GET /api/chat/conversations/:id - the stored conversation (questions, answers, citations) */
chatRouter.get('/conversations/:id', async (req, res) => {
  res.json(await getConversation(req.params.id));
});
