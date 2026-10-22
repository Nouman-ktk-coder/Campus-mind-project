import mongoose from 'mongoose';
import { env } from '../config/env.ts';
import { logger } from './logger.ts';

/** Only fields defined in a schema can be used in query filters (typos fail instead of matching everything). */
mongoose.set('strictQuery', true);

/**
 * Opens the single shared MongoDB connection (Mongoose keeps a connection pool behind it).
 * Called once at startup in server.ts - the API does not start without a database.
 */
export async function connectMongo(): Promise<void> {
  const connection = mongoose.connection;
  connection.on('disconnected', () => logger.warn('MongoDB disconnected'));
  connection.on('reconnected', () => logger.info('MongoDB reconnected'));
  connection.on('error', (err) => logger.error({ err }, 'MongoDB connection error'));

  await mongoose.connect(env.MONGODB_URI, {
    serverSelectionTimeoutMS: 5000, // fail fast if Mongo is not running
    maxPoolSize: 10,
  });
  logger.info(`MongoDB connected to database "${connection.name}"`);
}

export async function disconnectMongo(): Promise<void> {
  await mongoose.disconnect();
  logger.info('MongoDB connection closed');
}

/** 1 = connected (used by the readiness check). */
export const isMongoConnected = (): boolean => mongoose.connection.readyState === 1;
