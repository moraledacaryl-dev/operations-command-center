'use client';

import { useEffect, useState } from 'react';
import Link from 'next/link';
import { Icon } from '@/components/Icon';
import { Top } from '@/components/Top';
import { api } from '@/lib/api';
import type { AppShortcut } from '@/lib/app-switcher';
import { useLatestRequest } from '@/lib/operation-hooks';

export function AppShortcuts() {
  const [links, setLinks] = useState<AppShortcut[]>();
  const [unavailable, setUnavailable] = useState(false);
  const begin = useLatestRequest();

  useEffect(() => {
    const refresh = () => {
      const current = begin();
      setLinks(undefined);
      setUnavailable(false);
      if (document.visibilityState !== 'visible') return;
      api.appShortcuts(current.signal).then(items => {
        if (current.isCurrent()) setLinks(items);
      }).catch(() => {
        if (current.isCurrent()) setUnavailable(true);
      });
    };
    const accountChanged = (event: StorageEvent) => {
      if (event.key === 'cc_user' || event.key === null) refresh();
    };
    const restored = (event: PageTransitionEvent) => {
      if (event.persisted) refresh();
    };
    refresh();
    document.addEventListener('visibilitychange', refresh);
    window.addEventListener('storage', accountChanged);
    window.addEventListener('pageshow', restored);
    return () => {
      document.removeEventListener('visibilitychange', refresh);
      window.removeEventListener('storage', accountChanged);
      window.removeEventListener('pageshow', restored);
    };
  }, [begin]);

  const apps = new Map<string, AppShortcut[]>();
  for (const shortcut of links || []) {
    const existing = apps.get(shortcut.app) || [];
    apps.set(shortcut.app, [...existing, shortcut]);
  }

  return <div className="ops-module">
    <Top title="Apps" />
    {unavailable && <p className="empty" role="status">Apps are unavailable for this account.</p>}
    {!unavailable && !links && <p className="empty" role="status">Loading your apps…</p>}
    <div className="ops-agenda">
      {Array.from(apps, ([app, shortcuts]) => <section key={app} className="ops-agenda-section" aria-label={app}>
        <h2>{app}</h2>
        <div className="ops-agenda-items">
          {shortcuts.map(({label, href}) => href.startsWith('/')
            ? <Link key={href} className="ops-agenda-item" href={href}><strong>{label}</strong></Link>
            : <a key={href} className="ops-agenda-item" href={href} rel="noreferrer">
              <strong>{label}</strong><Icon className="ops-row-arrow" name="external" />
            </a>)}
        </div>
      </section>)}
    </div>
  </div>;
}
