'use client';

import Link from 'next/link';
import { Icon } from '@/components/Icon';
import { Top } from '@/components/Top';
import { useAppShortcuts } from '@/lib/use-app-shortcuts';
import type { AppShortcut } from '@/lib/app-switcher';

export function AppShortcuts() {
  const {links, unavailable, refresh} = useAppShortcuts();
  const apps = new Map<string, AppShortcut[]>();
  for (const shortcut of links || []) {
    const existing = apps.get(shortcut.app) || [];
    apps.set(shortcut.app, [...existing, shortcut]);
  }

  return <div className="ops-module">
    <Top title="Apps" />
    {unavailable && <p className="empty" role="status">Apps are unavailable for this account. <button className="btn secondary" onClick={refresh}>Try again</button></p>}
    {!unavailable && !links && <p className="empty" role="status">Loading your apps…</p>}
    <div className="ops-agenda">
      {Array.from(apps, ([app, shortcuts]) => <section key={app} className="ops-agenda-section" aria-label={app}>
        <h2>{app}</h2>
        <div className="ops-agenda-items">
          {shortcuts.map(({label, href}) => href.startsWith('/')
            ? <Link key={href} className="ops-agenda-item" style={{minHeight:44}} href={href}><strong>{label}</strong></Link>
            : <a key={href} className="ops-agenda-item" style={{minHeight:44}} href={href} target="_blank" rel="noopener noreferrer">
              <strong>{label}</strong><Icon className="ops-row-arrow" name="external" />
            </a>)}
        </div>
      </section>)}
    </div>
  </div>;
}
