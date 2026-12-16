import multer from 'multer';
import { env } from '../config/env.ts';

/**
 * Multipart upload handling. Files are kept in memory (max MAX_UPLOAD_MB) so we can hash and validate them
 * before anything touches the disk.
 */
export const uploadSingleFile = multer({
  storage: multer.memoryStorage(),
  limits: { fileSize: env.MAX_UPLOAD_MB * 1024 * 1024, files: 1 },
}).single('file');
