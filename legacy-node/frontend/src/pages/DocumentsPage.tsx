import { useCallback, useEffect, useRef, useState, type DragEvent, type FormEvent } from 'react';
import { isNotImplemented } from '../api/client';
import { documindApi } from '../api/documind';
import type { DocumentItem, DocumentStatus } from '../api/types';
import { Icon } from '../components/Icon';
import { Notice } from '../components/Notice';

const ACCEPTED = ['.pdf', '.docx', '.md', '.txt'];

const STATUS_LABEL: Record<DocumentStatus, string> = {
  uploaded: 'Queued',
  processing: 'Reading',
  ready: 'Searchable',
  failed: 'Failed',
};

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
      else setError(e instanceof Error ? e.message : 'Could not load the library.');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  // While anything is queued or being read, refresh quietly every 3 seconds so statuses update by themselves.
  const busy = documents.some((d) => d.status === 'uploaded' || d.status === 'processing');
  useEffect(() => {
    if (!busy) return;
    const timer = setInterval(() => {
      documindApi
        .listDocuments()
        .then((list) => setDocuments(list.items))
        .catch(() => undefined);
    }, 3000);
    return () => clearInterval(timer);
  }, [busy]);

  function clearFile() {
    setFile(null);
    setTags('');
    if (inputRef.current) inputRef.current.value = '';
  }

  async function upload(event: FormEvent) {
    event.preventDefault();
    if (!file) return;
    setUploading(true);
    setError(null);
    try {
      await documindApi.uploadDocument(file, tags);
      clearFile();
      await load();
    } catch (e) {
      if (isNotImplemented(e)) setNotReady(true);
      else setError(e instanceof Error ? e.message : 'Upload failed.');
    } finally {
      setUploading(false);
    }
  }

  async function retry(doc: DocumentItem) {
    setError(null);
    try {
      const updated = await documindApi.reprocessDocument(doc.id);
      setDocuments((current) => current.map((d) => (d.id === doc.id ? updated : d)));
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Could not restart processing.');
    }
  }

  async function remove(doc: DocumentItem) {
    if (!window.confirm(`Delete "${doc.title}" and its search index?`)) return;
    try {
      await documindApi.deleteDocument(doc.id);
      setDocuments((current) => current.filter((d) => d.id !== doc.id));
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Delete failed.');
    }
  }

  function onDrop(event: DragEvent) {
    event.preventDefault();
    setDragging(false);
    const dropped = event.dataTransfer.files[0];
    if (dropped) setFile(dropped);
  }

  const searchable = documents.filter((d) => d.status === 'ready').length;

  return (
    <div className="page">
      <header className="page-head">
        <h1>Library</h1>
        <p className="lede">
          The documents DocuMind reads from. Answers only ever come from what you add here.
        </p>
        {documents.length > 0 && (
          <p className="page-head__meta">
            {documents.length} {documents.length === 1 ? 'document' : 'documents'}, {searchable} searchable
          </p>
        )}
      </header>

      {notReady && (
        <Notice>
          The documents API (<code>/api/documents</code>) wasn't found. Restart the backend with{' '}
          <code>npm run dev</code> so it picks up the latest routes.
        </Notice>
      )}
      {error && <Notice tone="error">{error}</Notice>}

      <form className="intake" onSubmit={upload}>
        <label
          className="intake__drop"
          data-dragging={dragging || undefined}
          data-filled={file ? true : undefined}
          onDragOver={(e) => {
            e.preventDefault();
            setDragging(true);
          }}
          onDragLeave={() => setDragging(false)}
          onDrop={onDrop}
        >
          <input
            ref={inputRef}
            className="visually-hidden"
            type="file"
            accept={ACCEPTED.join(',')}
            onChange={(e) => setFile(e.target.files?.[0] ?? null)}
          />
          <span className="intake__icon">
            <Icon name="upload" size={22} />
          </span>
          {file ? (
            <span className="intake__text">
              <span className="intake__title">{file.name}</span>
              <span className="intake__hint">{formatSize(file.size)}, ready to add</span>
            </span>
          ) : (
            <span className="intake__text">
              <span className="intake__title">Add a document</span>
              <span className="intake__hint">Drop a file here or choose one. PDF, Word, Markdown or text, up to 20 MB.</span>
            </span>
          )}
        </label>

        {file && (
          <div className="intake__details">
            <label className="field">
              <span className="field__label">Tags</span>
              <input
                className="input"
                placeholder="hr, policy"
                value={tags}
                onChange={(e) => setTags(e.target.value)}
              />
            </label>
            <div className="intake__actions">
              <button type="button" className="button button--quiet" onClick={clearFile}>
                Cancel
              </button>
              <button className="button" type="submit" disabled={uploading}>
                {uploading ? 'Adding…' : 'Add to library'}
              </button>
            </div>
          </div>
        )}
      </form>

      <section className="shelf" aria-labelledby="shelf-title">
        <div className="shelf__head">
          <h2 id="shelf-title">Documents</h2>
          <button className="icon-button" onClick={() => void load()} disabled={loading} aria-label="Refresh list">
            <Icon name="refresh" size={17} />
          </button>
        </div>

        {loading ? (
          <p className="shelf__empty">Loading the library…</p>
        ) : documents.length === 0 ? (
          <p className="shelf__empty">
            Nothing here yet. Add a policy, contract or manual above, then ask it questions on the Ask page.
          </p>
        ) : (
          <table className="ledger">
            <thead>
              <tr>
                <th scope="col">Document</th>
                <th scope="col">Status</th>
                <th scope="col" className="num">Passages</th>
                <th scope="col" className="num">Size</th>
                <th scope="col">Added</th>
                <th scope="col">
                  <span className="visually-hidden">Actions</span>
                </th>
              </tr>
            </thead>
            <tbody>
              {documents.map((doc) => (
                <tr key={doc.id}>
                  <td>
                    <div className="doc">
                      <span className={`doc__type doc__type--${extension(doc.originalName)}`}>
                        {extension(doc.originalName)}
                      </span>
                      <span>
                        <span className="doc__title">{doc.title}</span>
                        <span className="doc__meta">
                          {doc.originalName}
                          {doc.tags.map((tag) => (
                            <span key={tag} className="tag">
                              {tag}
                            </span>
                          ))}
                        </span>
                      </span>
                    </div>
                  </td>
                  <td>
                    <span className={`status status--${doc.status}`}>{STATUS_LABEL[doc.status]}</span>
                    {doc.status === 'failed' && (
                      <span className="status__detail">
                        {doc.error ?? 'Processing failed.'}{' '}
                        <button className="link-button" onClick={() => void retry(doc)}>
                          Try again
                        </button>
                      </span>
                    )}
                  </td>
                  <td className="num">{doc.chunkCount || '–'}</td>
                  <td className="num">{formatSize(doc.sizeBytes)}</td>
                  <td className="muted">{formatDate(doc.createdAt)}</td>
                  <td className="actions">
                    <button className="icon-button icon-button--danger" onClick={() => void remove(doc)} aria-label={`Delete ${doc.title}`}>
                      <Icon name="trash" size={17} />
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </section>
    </div>
  );
}

function extension(name: string): string {
  const ext = name.split('.').pop()?.toLowerCase() ?? '';
  return ['pdf', 'docx', 'md', 'txt'].includes(ext) ? ext : 'file';
}

function formatSize(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${Math.round(bytes / 1024)} KB`;
  return `${(bytes / 1024 / 1024).toFixed(1)} MB`;
}

function formatDate(iso: string): string {
  return new Date(iso).toLocaleDateString(undefined, { day: 'numeric', month: 'short', year: 'numeric' });
}
