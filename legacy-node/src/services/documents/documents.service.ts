import { extname, basename } from 'node:path';
import { Types, type RootFilterQuery } from 'mongoose';
import { deleteDocumentVectors } from '../../ai/index.ts';
import { deleteFile, saveFile } from '../../lib/file-storage.ts';
import { sha256 } from '../../lib/hash.ts';
import { HttpError } from '../../lib/http-error.ts';
import { logger } from '../../lib/logger.ts';
import { ChunkModel } from '../../models/chunk.model.ts';
import { DocumentModel, type DocumentRecord } from '../../models/document.model.ts';
import { enqueueIngestion } from '../ingestion/ingestion.queue.ts';
import { toDocumentDto, type DocumentDto } from './document.mapper.ts';

/** File types the ingestion pipeline can read. */
export const SUPPORTED_TYPES: Record<string, string> = {
  '.pdf': 'application/pdf',
  '.docx': 'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
  '.md': 'text/markdown',
  '.txt': 'text/plain',
};

export interface UploadInput {
  file: Express.Multer.File | undefined;
  title?: string;
  tags: string[];
}

/**
 * Saves the file, records it in MongoDB with status "uploaded" and queues it for ingestion.
 * The request returns immediately; reading + embedding happens in the background (status -> processing -> ready).
 */
export async function uploadDocument({ file, title, tags }: UploadInput): Promise<DocumentDto> {
  if (!file) throw new HttpError(400, 'Choose a file to upload (form field "file")');
  if (file.size === 0) throw new HttpError(400, 'The file is empty');

  // Multer decodes file names as latin1; convert so names like "Präsentation.pdf" survive.
  const originalName = Buffer.from(file.originalname, 'latin1').toString('utf8');
  const extension = extname(originalName).toLowerCase();
  const mimeType = SUPPORTED_TYPES[extension];
  if (!mimeType) {
    throw new HttpError(
      415,
      `"${extension || 'no extension'}" files aren't supported. Upload ${Object.keys(SUPPORTED_TYPES).join(', ')}.`,
    );
  }

  const hash = sha256(file.buffer);
  const existing = await DocumentModel.findOne({ sha256: hash }).select('_id title').lean();
  if (existing) {
    throw new HttpError(409, `This file is already in the library as "${existing.title}"`, {
      documentId: existing._id.toString(),
    });
  }

  const id = new Types.ObjectId();
  const now = new Date();
  const storagePath = `${now.getFullYear()}/${String(now.getMonth() + 1).padStart(2, '0')}/${id.toString()}${extension}`;
  await saveFile(storagePath, file.buffer);

  try {
    const document = await DocumentModel.create({
      _id: id,
      title: title?.trim() || basename(originalName, extname(originalName)),
      originalName,
      mimeType,
      sizeBytes: file.size,
      sha256: hash,
      storagePath,
      tags,
      status: 'uploaded',
    });
    enqueueIngestion(document._id.toString());
    return toDocumentDto(document);
  } catch (error) {
    await deleteFile(storagePath).catch(() => undefined); // don't leave an orphan file
    if ((error as { code?: number }).code === 11000) throw new HttpError(409, 'This file is already in the library');
    throw error;
  }
}

export interface ListQuery {
  page: number;
  pageSize: number;
  status?: string;
  tag?: string;
  search?: string;
}

export async function listDocuments(query: ListQuery) {
  const filter: RootFilterQuery<DocumentRecord> = {};
  if (query.status) filter.status = query.status;
  if (query.tag) filter.tags = query.tag;
  if (query.search) {
    const pattern = { $regex: escapeRegex(query.search), $options: 'i' };
    filter.$or = [{ title: pattern }, { originalName: pattern }];
  }

  const [items, total] = await Promise.all([
    DocumentModel.find(filter)
      .sort({ createdAt: -1 })
      .skip((query.page - 1) * query.pageSize)
      .limit(query.pageSize),
    DocumentModel.countDocuments(filter),
  ]);
  return { items: items.map(toDocumentDto), page: query.page, pageSize: query.pageSize, total };
}

export async function getDocument(id: Types.ObjectId): Promise<DocumentDto> {
  return toDocumentDto(await findOrThrow(id));
}

/** The chunks a document was split into - handy to see what retrieval actually searches. */
export async function getDocumentChunks(id: Types.ObjectId) {
  await findOrThrow(id);
  const chunks = await ChunkModel.find({ documentId: id }).sort({ chunkIndex: 1 }).lean();
  return chunks.map((c) => ({
    id: c._id.toString(),
    chunkIndex: c.chunkIndex,
    pageNumber: c.pageNumber ?? null,
    tokenEstimate: c.tokenEstimate,
    text: c.text,
  }));
}

/** Runs ingestion again (e.g. after a failure, or after changing chunk size). */
export async function reprocessDocument(id: Types.ObjectId): Promise<DocumentDto> {
  const document = await findOrThrow(id);
  if (document.status === 'processing') throw new HttpError(409, 'This document is being processed right now');
  document.status = 'uploaded';
  document.error = null;
  await document.save();
  enqueueIngestion(document._id.toString());
  return toDocumentDto(document);
}

/** Deletes the vectors, chunks, record and file. Vectors go first: if Chroma is down, nothing is deleted. */
export async function deleteDocument(id: Types.ObjectId): Promise<void> {
  const document = await findOrThrow(id);
  if (document.status === 'processing') throw new HttpError(409, 'Wait until processing finishes, then delete');

  try {
    await deleteDocumentVectors(document._id.toString());
  } catch (error) {
    logger.error({ err: error, documentId: id.toString() }, 'Could not delete vectors');
    throw new HttpError(503, 'The vector database is unavailable, so the document was not deleted. Try again shortly.');
  }
  await ChunkModel.deleteMany({ documentId: document._id });
  await document.deleteOne();
  await deleteFile(document.storagePath).catch((err: unknown) =>
    logger.warn({ err, path: document.storagePath }, 'Could not delete stored file'),
  );
}

async function findOrThrow(id: Types.ObjectId) {
  const document = await DocumentModel.findById(id);
  if (!document) throw new HttpError(404, 'Document not found');
  return document;
}

function escapeRegex(text: string): string {
  return text.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
}
