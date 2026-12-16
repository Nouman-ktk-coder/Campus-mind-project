/**
 * Rough token count without calling the API: ~4 characters per token for English text.
 * Good enough to budget chunk sizes and how much context fits in a prompt; the API reports exact counts.
 */
export const estimateTokens = (text: string): number => Math.ceil(text.length / 4);
