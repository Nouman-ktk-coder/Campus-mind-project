import { useCallback, useEffect, useRef, useState, type DragEvent, type FormEvent } from 'react';
import { ApiError, isNotImplemented } from '../api/client';
import { documindApi } from '../api/documind';
import type { DocumentItem } from '../api/types';
import { Notice } from '../components/Notice';

const ACCEPTED = '.pdf,.docx,.md,.txt';

export function DocumentsPage() {
  const [documents, setDocuments] = useState<DocumentItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [notReady, setNotReady] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const [file, setFile] = useState<File | null>(null);
  const [tags, setTags] = useState('');
  const [uploading, setUploading] = useState(false);
  const [dragging, setDragging] = useState(false);
  const inputRef = useRef<HTMLInputElement>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const list = await documindApi.listDocuments();
      setDocuments(list.items);
      setNotReady(false);
    } catch (e) {
      if (isNotImplemented(e)) setNotReady(true);
      else setError(e instanceof Error ? e.message : 'Could not load documents');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  async function upload(event: FormEvent) {
    event.preventDefault();
    if (!file) return;
    setUploading(true);
    setError(null);
    try {
      await documindApi.uploadDocument(file, tags);
      setFile(null);
      setTags('');
      if (inputRef.current) inputRef.current.value = '';
      await load();
    } catch (e) {
      if (isNotImplemented(e)) setNotReady(true);
      else setError(e instanceof ApiError ? e.message : 'Upload failed');
    } finally {
      setUploading(false);
    }
  }

  async function remove(doc: DocumentItem) {
    if (!window.confirm(`Delete "${doc.title}"?`)) return;
    try {
      await documindApi.deleteDocument(doc.id);
      setDocuments((current) => current.filter((d) => d.id !== doc.id));
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Delete failed');
    }
  }

  function onDrop(event: DragEvent) {
    event.preventDefault();
    setDragging(false);
    const dropped = event.dataTransfer.files[0];
    if (dropped) setFile(dropped);
  }

  return (
    <section className="page">
      <header className="page__header">
        <div>
          <h1>Documents</h1>
          <p className="muted">The knowledge base DocuMind answers from. PDF, Word, Markdown or text, up to 20 MB.</p>
        </div>
      </header>

      {notReady && (
        <Notice>
          The documents API isn't built yet. It arrives in <strong>step 2</strong> (upload + MongoDB). This page will
          start working as soon as <code>/api/documents</code> exists.
        </Notice>
      )}
      {error && <Notice tone="error">{error}</Notice>}

      <form className="upload" onSubmit={upload}>
        <label
          className={`dropzone${dragging ? ' dropzone--active' : ''}`}
          onDragOver={(e) => {
            e.preventDefault();
            setDragging(true);
          }}
          onDragLeave={() => setDragging(false)}
          onDrop={onDrop}
        >
          <input
            ref={inputRef}
            type="file"
            accept={ACCEPTED}
            onChange={(e) => setFile(e.target.files?.[0] ?? null)}
          />
          <span className="dropzone__title">{file ? file.name : 'Drop a file here or click to choose'}</span>
          <span className="muted small">{file ? formatSize(file.size) : ACCEPTED.replaceAll(',', '  ')}</span>
        </label>
        <div className="upload__row">
          <input
            className="input"
            placeholder="Tags, comma-separated (e.g. hr, policy)"
            value={tags}
            onChange={(e) => setTags(e.target.value)}
          />
          <button className="button" type="submit" disabled={!file || uploading}>
            {uploading ? 'Uploading…' : 'Upload'}
          </button>
        </div>
      </form>

      <div className="card">
        <div className="card__header">
          <h2>Library</h2>
          <button className="button button--ghost" onClick={() => void load()} disabled={loading}>
            Refresh
          </button>
        </div>
        {loading ? (
          <p className="muted pad">Loading…</p>
        ) : documents.length === 0 ? (
          <p className="muted pad">No documents yet.</p>
        ) : (
          <table className="table">
            <thead>
              <tr>
                <th>Title</th>
                <th>Status</th>
                <th>Chunks</th>
                <th>Size</th>
                <th>Added</th>
                <th aria-label="actions" />
              </tr>
            </thead>
            <tbody>
              {documents.map((doc) => (
                <tr key={doc.id}>
                  <td>
                    <div className="strong">{doc.title}</div>
                    <div className="muted small">
                      {doc.originalName}
                      {doc.tags.map((tag) => (
                        <span key={tag} className="tag">
                          {tag}
                        </span>
                      ))}
                    </div>
                  </td>
                  <td>
                    <span className={`status status--${doc.status}`} title={doc.error ?? undefined}>
                      {doc.status}
                    </span>
                  </td>
                  <td>{doc.chunkCount}</td>
                  <td>{formatSize(doc.sizeBytes)}</td>
                  <td className="muted">{new Date(doc.createdAt).toLocaleDateString()}</td>
                  <td>
                    <button className="button button--ghost button--danger" onClick={() => void remove(doc)}>
                      Delete
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
    </section>
  );
}

function formatSize(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / 1024 / 1024).toFixed(1)} MB`;
}
