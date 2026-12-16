import mammoth from 'mammoth';
import { PDFParse } from 'pdf-parse';
import type { TextSection } from '../../ai/index.ts';

/**
 * Turns a stored file into plain-text sections.
 * PDFs become one section per page, so every chunk later knows its page number (for citations).
 */
export async function extractText(data: Buffer, mimeType: string): Promise<{ sections: TextSection[]; pageCount: number | null }> {
  switch (mimeType) {
    case 'application/pdf':
      return extractPdf(data);
    case 'application/vnd.openxmlformats-officedocument.wordprocessingml.document': {
      const { value } = await mammoth.extractRawText({ buffer: data });
      return { sections: [{ text: value }], pageCount: null }; // Word files have no fixed pages
    }
    case 'text/markdown':
    case 'text/plain':
      return { sections: [{ text: data.toString('utf8') }], pageCount: null };
    default:
      throw new Error(`No text extractor for ${mimeType}`);
  }
}

async function extractPdf(data: Buffer) {
  const parser = new PDFParse({ data: new Uint8Array(data) });
  try {
    const result = await parser.getText();
    return {
      sections: result.pages.map((page) => ({ text: page.text, pageNumber: page.num })),
      pageCount: result.total,
    };
  } finally {
    await parser.destroy(); // frees the PDF engine's memory
  }
}
