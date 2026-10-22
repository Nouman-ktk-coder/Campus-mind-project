import { useEffect, useState } from 'react';
import { documindApi } from '../api/documind';

type State = 'checking' | 'online' | 'offline';

/** Polls GET /api/health every 15 seconds and shows whether the backend is up. */
export function HealthBadge() {
  const [state, setState] = useState<State>('checking');

  useEffect(() => {
    let cancelled = false;
    const check = () =>
      documindApi
        .health()
        .then(() => !cancelled && setState('online'))
        .catch(() => !cancelled && setState('offline'));

    void check();
    const timer = setInterval(check, 15_000);
    return () => {
      cancelled = true;
      clearInterval(timer);
    };
  }, []);

  const label = { checking: 'Checking API…', online: 'API online', offline: 'API offline' }[state];
  return (
    <span className={`health health--${state}`} title="GET /api/health">
      <span className="health__dot" />
      {label}
    </span>
  );
}
