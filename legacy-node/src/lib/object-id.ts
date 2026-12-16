import { isValidObjectId, Types } from 'mongoose';
import { HttpError } from './http-error.ts';

const OBJECT_ID = /^[a-f\d]{24}$/i;

/** Validates a route parameter as a MongoDB id: 400 for garbage instead of a database error (500). */
export function parseObjectId(value: unknown, name = 'id'): Types.ObjectId {
  if (typeof value !== 'string' || !OBJECT_ID.test(value) || !isValidObjectId(value)) {
    throw new HttpError(400, `Invalid ${name}`);
  }
  return new Types.ObjectId(value);
}
