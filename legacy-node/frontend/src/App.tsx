import { useEffect, useState } from 'react';
import { HealthBadge } from './components/HealthBadge';
import { Icon, type IconName } from './components/Icon';
import { ChatPage } from './pages/ChatPage';
import { DocumentsPage } from './pages/DocumentsPage';

type Page = 'library' | 'ask';

const NAV: { id: Page; label: string; icon: IconName }[] = [
  { id: 'library', label: 'Library', icon: 'library' },
  { id: 'ask', label: 'Ask', icon: 'ask' },
];

/** The current page lives in the URL hash (#library / #ask) so refresh and back/forward work. */
const pageFromHash = (): Page => (window.location.hash === '#ask' ? 'ask' : 'library');

export default function App() {
  const [page, setPage] = useState<Page>(pageFromHash);

  useEffect(() => {
    const onHashChange = () => setPage(pageFromHash());
    window.addEventListener('hashchange', onHashChange);
    return () => window.removeEventListener('hashchange', onHashChange);
  }, []);

  return (
    <div className="shell">
      <aside className="rail">
        <a className="wordmark" href="#library" aria-label="DocuMind home">
          <img src="/favicon.svg" alt="" width={26} height={26} />
          <span>DocuMind</span>
        </a>
        <nav className="nav" aria-label="Main">
          {NAV.map((item) => (
            <a
              key={item.id}
              href={`#${item.id}`}
              className="nav__item"
              aria-current={page === item.id ? 'page' : undefined}
            >
              <Icon name={item.icon} />
              <span>{item.label}</span>
            </a>
          ))}
        </nav>
        <div className="rail__footer">
          <HealthBadge />
        </div>
      </aside>
      <main className="main">{page === 'ask' ? <ChatPage /> : <DocumentsPage />}</main>
    </div>
  );
}
