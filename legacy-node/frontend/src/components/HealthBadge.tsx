import { useEffect, useState } from 'react';
import { documindApi } from '../api/documind';

type State = 'checking' | 'online' | 'offline';

const LABEL: Record<State, string> = {
  checking: 'Checking connection',
  online: 'API connected',
  offline: 'API unreachable',
};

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

  return (
    <p className={`health health--${state}`} role="status" title="GET /api/health">
      <span className="health__dot" aria-hidden="true" />
      {LABEL[state]}
    </p>
  );
}
