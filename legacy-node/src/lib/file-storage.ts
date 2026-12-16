import { mkdir, readFile, rm, writeFile } from 'node:fs/promises';
import { dirname, resolve, sep } from 'node:path';
import { env } from '../config/env.ts';

/**
 * Uploaded files on local disk under UPLOAD_DIR. Paths stored in MongoDB are relative ("2026/10/<id>.pdf"),
 * so the folder can move. Swapping this file for S3/Azure Blob later would not change any other code.
 */
const root = resolve(env.UPLOAD_DIR);

function absolute(relativePath: string): string {
  const full = resolve(root, relativePath);
  if (!full.startsWith(root + sep)) throw new Error(`Invalid storage path: ${relativePath}`); // no "../" escapes
  return full;
}

export async function saveFile(relativePath: string, data: Buffer): Promise<void> {
  const full = absolute(relativePath);
  await mkdir(dirname(full), { recursive: true });
  await writeFile(full, data, { flag: 'wx' }); // never overwrite an existing file
}

export const readStoredFile = (relativePath: string): Promise<Buffer> => readFile(absolute(relativePath));

export async function deleteFile(relativePath: string): Promise<void> {
  await rm(absolute(relativePath), { force: true });
}
