import { Router } from 'express';
import { z } from 'zod';
import { parseObjectId } from '../lib/object-id.ts';
import { uploadLimiter } from '../middleware/rate-limit.ts';
import { uploadSingleFile } from '../middleware/upload.ts';
import { DOCUMENT_STATUSES } from '../models/document.model.ts';
import {
  deleteDocument,
  getDocument,
  getDocumentChunks,
  listDocuments,
  reprocessDocument,
  uploadDocument,
} from '../services/documents/documents.service.ts';

export const documentsRouter = Router();

/** Text fields sent along with the file. Tags arrive as "hr, policy" and become ["hr", "policy"]. */
const UploadFields = z.object({
  title: z.string().trim().max(200).optional(),
  tags: z
    .string()
    .optional()
    .transform((value) =>
      [...new Set((value ?? '').split(',').map((t) => t.trim().toLowerCase()).filter(Boolean))].slice(0, 20),
    ),
});

const ListQuery = z.object({
  page: z.coerce.number().int().min(1).default(1),
  pageSize: z.coerce.number().int().min(1).max(100).default(50),
  status: z.enum(DOCUMENT_STATUSES).optional(),
  tag: z.string().trim().toLowerCase().max(40).optional(),
  search: z.string().trim().max(100).optional(),
});

/** POST /api/documents - multipart: file (+ optional title, tags). Returns 201 with status "uploaded". */
documentsRouter.post('/', uploadLimiter, uploadSingleFile, async (req, res) => {
  const fields = UploadFields.parse(req.body ?? {});
  const document = await uploadDocument({ file: req.file, title: fields.title, tags: fields.tags });
  res.status(201).json(document);
});

/** GET /api/documents?page&pageSize&status&tag&search - newest first */
documentsRouter.get('/', async (req, res) => {
  res.json(await listDocuments(ListQuery.parse(req.query)));
});

documentsRouter.get('/:id', async (req, res) => {
  res.json(await getDocument(parseObjectId(req.params.id)));
});

/** GET /api/documents/:id/chunks - the pieces the document was split into (what retrieval searches) */
documentsRouter.get('/:id/chunks', async (req, res) => {
  res.json({ items: await getDocumentChunks(parseObjectId(req.params.id)) });
});

/** POST /api/documents/:id/reprocess - run ingestion again */
documentsRouter.post('/:id/reprocess', async (req, res) => {
  res.status(202).json(await reprocessDocument(parseObjectId(req.params.id)));
});

documentsRouter.delete('/:id', async (req, res) => {
  await deleteDocument(parseObjectId(req.params.id));
  res.status(204).end();
});
