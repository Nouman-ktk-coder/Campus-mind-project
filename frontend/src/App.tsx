import { useEffect, useState } from 'react';
import { HealthBadge } from './components/HealthBadge';
import { ChatPage } from './pages/ChatPage';
import { DocumentsPage } from './pages/DocumentsPage';

type Page = 'documents' | 'chat';

const NAV: { id: Page; label: string; hint: string }[] = [
  { id: 'documents', label: 'Documents', hint: 'Upload & manage' },
  { id: 'chat', label: 'Ask', hint: 'Q&A with citations' },
];

/** The current page lives in the URL hash (#documents / #chat) so refresh and back/forward work. */
function pageFromHash(): Page {
  return window.location.hash === '#chat' ? 'chat' : 'documents';
}

export default function App() {
  const [page, setPage] = useState<Page>(pageFromHash);

  useEffect(() => {
    const onHashChange = () => setPage(pageFromHash());
    window.addEventListener('hashchange', onHashChange);
    return () => window.removeEventListener('hashchange', onHashChange);
  }, []);

  return (
    <div className="shell">
      <aside className="sidebar">
        <div className="brand">
          <img src="/favicon.svg" alt="" width={28} height={28} />
          <span>DocuMind</span>
        </div>
        <nav className="nav">
          {NAV.map((item) => (
            <a key={item.id} href={`#${item.id}`} className={`nav__item${page === item.id ? ' nav__item--active' : ''}`}>
              <span>{item.label}</span>
              <span className="nav__hint">{item.hint}</span>
            </a>
          ))}
        </nav>
        <div className="sidebar__footer">
          <HealthBadge />
        </div>
      </aside>
      <main className="main">{page === 'chat' ? <ChatPage /> : <DocumentsPage />}</main>
    </div>
  );
}
